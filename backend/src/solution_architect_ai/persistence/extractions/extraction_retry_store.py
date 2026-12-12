from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from sqlalchemy import Select, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    CorrectedQuestionStep,
    EvidenceFailureRecord,
)
from solution_architect_ai.application.models.outbound.extraction_retry_models import (
    ExtractionRetrySnapshot,
)
from solution_architect_ai.persistence.clarifications.clarification_execution import active_elapsed
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    ClarificationStepRow,
)
from solution_architect_ai.persistence.extractions.evidence_failure_models import EvidenceFailureRow
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.extractions.extraction_retry_models import ExtractionRetryRow
from solution_architect_ai.persistence.extractions.extraction_store import extraction_view
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.persistence.stored_data import read_stored_json


def retry_digest(run_id: UUID, command: ExtractionRetry) -> str:
    return sha256(f"{run_id}:{command.model_dump_json(exclude_none=True)}".encode()).hexdigest()


class SqlAlchemyExtractionRetryStore:
    def __init__(self, session: AsyncSession, *, task_id: UUID = DEFAULT_TASK_ID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def lock_operation(self, operation_id: UUID) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"extraction-retry:{self.task_id}:{operation_id}"},
        )

    async def lock_run(self, run_id: UUID) -> None:
        owned: UUID | None = await self.session.scalar(
            select(ExtractionRow.id)
            .where(ExtractionRow.id == run_id, ExtractionRow.task_id == self.task_id)
            .with_for_update()
        )
        if owned is None:
            raise Missing("extraction")

    async def snapshot(self, run_id: UUID, *, lock: bool = False) -> ExtractionRetrySnapshot:
        query: Select[ExtractionRow] = select(ExtractionRow).where(
            ExtractionRow.id == run_id, ExtractionRow.task_id == self.task_id
        )
        row: ExtractionRow | None = await self.session.scalar(
            query.with_for_update() if lock else query
        )
        if row is None:
            raise Missing("extraction")
        view: ExtractionView = extraction_view(row)
        if view.id != run_id or view.status.value != row.status:
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        state: ClarificationRunRow | None = await self.session.get(
            ClarificationRunRow, run_id, with_for_update=lock
        )
        active: bool = False
        if state is not None:
            view.elapsed_seconds = max(view.elapsed_seconds, active_elapsed(state))
            active = (
                state.active_started is not None
                and state.heartbeat_at is not None
                and datetime.now(UTC) - state.heartbeat_at < timedelta(seconds=5)
            )
        attempts: int = (
            await self.session.scalar(
                select(func.count())
                .select_from(ExtractionRetryRow)
                .where(ExtractionRetryRow.run_id == run_id)
            )
        ) or 0
        failure: EvidenceFailureRow | None = await self.session.scalar(
            select(EvidenceFailureRow).where(
                EvidenceFailureRow.run_id == run_id,
                EvidenceFailureRow.requests == view.requests,
            )
        )
        record: EvidenceFailureRecord | None = (
            read_stored_json(
                EvidenceFailureRecord,
                failure.snapshot_json,
                failure=StoredExtractionCorrupt("stored_evidence_failure_corrupt"),
            )
            if failure is not None
            else None
        )
        return ExtractionRetrySnapshot(view, attempts, active, row.context_digest, record)

    async def replay(self, run_id: UUID, command: ExtractionRetry) -> ExtractionRetryReceipt | None:
        row: ExtractionRetryRow | None = await self.session.get(
            ExtractionRetryRow, (self.task_id, command.operation_id)
        )
        if row is not None:
            if row.digest != retry_digest(run_id, command):
                raise ExtractionRetryConflict("operation_payload_changed")
            return read_stored_json(
                ExtractionRetryReceipt,
                row.receipt_json,
                failure=StoredExtractionCorrupt("stored_retry_corrupt"),
            )
        await guard_operation_scope(
            self.session,
            "extraction_retry",
            command.operation_id,
            select(ExtractionRetryRow.operation_id).where(
                ExtractionRetryRow.operation_id == command.operation_id,
                ExtractionRetryRow.task_id != self.task_id,
            ),
        )
        return None

    async def enqueue(
        self,
        run_id: UUID,
        command: ExtractionRetry,
        previous: ExtractionRetrySnapshot,
        queued: ExtractionView,
        corrected_step: CorrectedQuestionStep | None = None,
    ) -> ExtractionRetryReceipt:
        if queued.id != run_id or previous.view.id != run_id:
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        row: ExtractionRow | None = await self.session.scalar(
            select(ExtractionRow)
            .where(ExtractionRow.id == run_id, ExtractionRow.task_id == self.task_id)
            .with_for_update()
        )
        if row is None:
            raise Missing("extraction")
        receipt: ExtractionRetryReceipt = ExtractionRetryReceipt(
            operation_id=command.operation_id,
            run_id=run_id,
            retry_number=previous.attempts_used + 1,
            expected_requests=command.expected_requests,
        )
        self.session.add(
            ExtractionRetryRow(
                task_id=self.task_id,
                operation_id=command.operation_id,
                run_id=run_id,
                retry_number=receipt.retry_number,
                digest=retry_digest(run_id, command),
                previous_snapshot_json=row.snapshot_json,
                receipt_json=receipt.model_dump_json(),
                source_correction_json=corrected_step.audit.model_dump_json()
                if corrected_step is not None
                else None,
            )
        )
        if corrected_step is not None:
            self.session.add(
                ClarificationStepRow(
                    run_id=run_id,
                    step_key=corrected_step.step_key,
                    result_json=corrected_step.result.model_dump_json(),
                )
            )
        budget: ClarificationRunRow | None = await self.session.get(ClarificationRunRow, run_id)
        if budget is not None:
            # Account for the bounded heartbeat tail of an interrupted segment before
            # begin_segment starts measuring another one from active_seconds.
            budget.active_seconds = max(budget.active_seconds, queued.elapsed_seconds)
            budget.active_started, budget.heartbeat_at = None, None
        row.status, row.snapshot_json = queued.status.value, queued.model_dump_json()
        await self.session.flush()
        return receipt
