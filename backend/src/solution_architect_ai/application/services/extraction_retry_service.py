from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.policies.extraction_retry_policy import (
    retry_block_reason,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_source_correction import (
    ClarificationSourceCorrection,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_context_assembler import (
    ExtractionContextAssembler,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryAvailability,
    ExtractionRetryReason,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    CorrectedQuestionStep,
)
from solution_architect_ai.application.models.outbound.extraction_retry_models import (
    ExtractionRetrySnapshot,
)
from solution_architect_ai.application.protocols.outbound.extraction_retry_protocols import (
    ExtractionRetryStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.domain.runs import RunStatus


class ExtractionRetryService:
    def __init__(
        self,
        extraction_retry_store_context: StoreContext[ExtractionRetryStore],
        extraction_context_assembler: ExtractionContextAssembler,
        actor: ActorContext,
        clarification_source_correction: ClarificationSourceCorrection,
    ) -> None:
        self._stores: StoreContext[ExtractionRetryStore] = extraction_retry_store_context
        self._context: ExtractionContextAssembler = extraction_context_assembler
        self._actor: ActorContext = actor
        self._source_correction: ClarificationSourceCorrection = clarification_source_correction

    async def availability(self, run_id: UUID) -> ExtractionRetryAvailability:
        store: ExtractionRetryStore
        async with self._stores.open() as store:
            snapshot: ExtractionRetrySnapshot = await store.snapshot(run_id)
        reason: ExtractionRetryReason | None = (
            await self._reason(snapshot)
            if self._actor.can_write
            else ExtractionRetryReason.PERMISSION_DENIED
        )
        return ExtractionRetryAvailability(
            eligible=reason is None,
            attempts_used=snapshot.attempts_used,
            expected_requests=snapshot.view.requests,
            reason=reason,
            phase="clarifications" if snapshot.view.candidates_saved else "extraction",
            saved_requirements=len(snapshot.view.requirements),
            verified_requirements=sum(
                bool(requirement.sources)
                and all(source.status == EvidenceStatus.VERIFIED for source in requirement.sources)
                for requirement in snapshot.view.requirements
            ),
            failure=snapshot.evidence_failure.view
            if snapshot.evidence_failure is not None
            else None,
        )

    async def retry(self, run_id: UUID, command: ExtractionRetry) -> ExtractionRetryReceipt:
        ensure_can_write(self._actor)
        store: ExtractionRetryStore
        async with self._stores.open() as store:
            await store.lock_operation(command.operation_id)
            await store.lock_run(run_id)
            receipt: ExtractionRetryReceipt | None = await store.replay(run_id, command)
            if receipt is not None:
                return receipt
            snapshot: ExtractionRetrySnapshot = await store.snapshot(run_id, lock=True)
            if snapshot.view.requests != command.expected_requests:
                raise ExtractionRetryConflict("expected_requests_changed")
            reason: ExtractionRetryReason | None = await self._reason(snapshot)
            if reason is not None:
                raise ExtractionRetryConflict(reason.value)
            corrected_step: CorrectedQuestionStep | None = await self._prepare_source_correction(
                snapshot, command
            )
            queued: ExtractionView = ExtractionView.model_validate(
                {**snapshot.view.model_dump(), "status": RunStatus.QUEUED, "error_code": None}
            )
            return await store.enqueue(run_id, command, snapshot, queued, corrected_step)

    async def _prepare_source_correction(
        self, snapshot: ExtractionRetrySnapshot, command: ExtractionRetry
    ) -> CorrectedQuestionStep | None:
        if command.source_correction is None:
            return None
        if snapshot.evidence_failure is None or snapshot.view.error_code != "evidence_invalid":
            raise ExtractionRetryConflict("source_correction_invalid")
        run_id: UUID = snapshot.view.id
        try:
            return await self._source_correction.prepare(
                run_id, snapshot.evidence_failure, command.source_correction, self._actor
            )
        finally:
            # The worker must re-read immutable originals after the command.
            self._context.release_context(run_id)

    async def _reason(self, snapshot: ExtractionRetrySnapshot) -> ExtractionRetryReason | None:
        reason: ExtractionRetryReason | None = retry_block_reason(snapshot)
        if reason is not None:
            return reason
        run_id: UUID = snapshot.view.id
        self._context.release_context(run_id)
        try:
            await self._context.context(run_id)
        except DocumentFailure as error:
            if error.code == DocumentErrorCode.STORAGE_UNAVAILABLE:
                raise
            return ExtractionRetryReason.SOURCE_CHANGED
        except Conflict as error:
            return (
                ExtractionRetryReason.CONFIGURATION_CHANGED
                if error.code == "model_profile_changed"
                else ExtractionRetryReason.CONTEXT_CHANGED
            )
        finally:
            self._context.release_context(run_id)
        return None
