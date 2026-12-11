import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from time import monotonic
from typing import Final
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalBaseChanged,
    ProposalErrorCode,
    ProposalFailure,
    ProposalReasonRequired,
)
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.architecture.design_context import (
    build_context,
    focus_data_subject,
    focus_interaction_subject,
)
from solution_architect_ai.application.internal.architecture.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposal_applicability import (
    current_readiness_view,
    review_available,
)
from solution_architect_ai.application.internal.architecture.proposal_generation_snapshot import (
    generation_snapshot,
)
from solution_architect_ai.application.internal.architecture.proposal_lifecycle import (
    DEADLINE_EXCEEDED,
    command_digest,
    log_proposal_failure,
    proposal_actions,
    proposal_receipt,
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposal_mapping import (
    preview_view,
    requirement_choice,
    requirement_view,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalBasePins,
    ProposalPreflight,
    VerifiedProposalBase,
    require_same_proposal_base,
)
from solution_architect_ai.application.internal.architecture.proposal_review_services import (
    ProposalReviewServices,
)
from solution_architect_ai.application.internal.architecture.proposal_revision import (
    attach_previous_proposal,
    previous_proposal,
    require_current_source_coverage,
    require_revision_parent,
)
from solution_architect_ai.application.internal.architecture.proposal_runtime import ProposalRuntime
from solution_architect_ai.application.internal.architecture.proposal_staleness import (
    verify_stale_view,
)
from solution_architect_ai.application.internal.architecture.sketch_proposal_context import (
    attach_sketch,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.inbound.applicability_models import (
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalBasis,
    ProposalChoices,
    ProposalCommand,
    ProposalDecisionAudit,
    ProposalIdentity,
    ProposalIndexItem,
    ProposalProgress,
    ProposalReceipt,
    ProposalStatus,
    ProposalView,
    ProposalViewChoice,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement

logger: Final[logging.Logger] = logging.getLogger(__name__)


class ProposalService:
    def __init__(
        self,
        context: StoreContext[ProposalStore],
        preflight: ProposalPreflight,
        runtime: ProposalRuntime,
        task: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        review: ProposalReviewServices,
    ) -> None:
        self.context: StoreContext[ProposalStore] = context
        self.preflight: ProposalPreflight = preflight
        self.runtime: ProposalRuntime = runtime
        self.actor: ActorContext = task.actor
        self.task: ArchitectureTaskContext = task
        self.codec: ArchitectureCodec = codec
        self._review: ProposalReviewServices = review

    async def choices(self, chat_id: UUID) -> ProposalChoices:
        store: ProposalStore
        async with self.context.open() as store:
            await store.chat(chat_id)
        base: VerifiedProposalBase = await self.preflight.load()
        refs: set[EntityRevision] = set(base.pins.requirement_refs)
        return ProposalChoices(
            base_version=base.pins.version,
            base_digest=base.pins.digest,
            base_head=base.pins.effective_base_head,
            observed_head=base.pins.observed_head,
            requirements=tuple(
                requirement_choice(base.model, item)
                for item in base.model.requirements
                if EntityRevision(item.id, item.revision) in refs
            ),
            views=tuple(
                ProposalViewChoice(id=item.id, name=item.name) for item in base.model.views
            ),
        )

    async def index(self) -> tuple[ProposalIndexItem, ...]:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.index()

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.messages(chat_id)

    async def progress(self, proposal_id: UUID) -> ProposalProgress:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.progress(proposal_id)

    async def get(self, proposal_id: UUID) -> ProposalView:
        store: ProposalStore
        async with self.context.open() as store:
            record: ProposalRecord = await store.get(proposal_id)
        model: ArchitectureModel = await self._verify_record(record)
        view: ProposalView = await verify_stale_view(
            record.view, self.preflight, self.task, self.codec
        )
        if view.status == ProposalStatus.READY:
            try:
                current: VerifiedProposalBase = await self._current_base(record)
                view = current_readiness_view(record, current, self.codec)
            except ArchitectureFailure as error:
                view = view.with_status(
                    ProposalStatus.STALE, diagnostics=(*view.diagnostics, error.code)
                )
        return self._actions(
            ProposalView.model_validate(
                view.model_dump()
                | {"applicability_review_available": review_available(record, model)}
            )
        )

    async def _current_base(self, record: ProposalRecord) -> VerifiedProposalBase:
        current: VerifiedProposalBase = await self.preflight.load(
            record.view.base_version,
            record.view.base_digest,
            EntityRevision(record.command.requirement_id, record.command.requirement_revision),
            record.view.view_id,
        )
        require_same_proposal_base(
            TypeAdapter(ProposalBasePins).validate_json(record.pins_json), current.pins
        )
        return current

    def _actions(self, view: ProposalView) -> ProposalView:
        return view.with_actions(
            proposal_actions(view.status, write=self.actor.can_write, accept=True)
        )

    async def accept(self, proposal_id: UUID, command: ProposalCommand) -> ProposalView:
        ensure_can_write(self.actor)
        return self._actions(await self._review.acceptance.accept(proposal_id, command))

    async def applicability(self, proposal_id: UUID) -> ApplicabilityView:
        return await self._review.applicability.get(proposal_id)

    async def confirm_applicability(
        self, proposal_id: UUID, command: ConfirmApplicability
    ) -> ProposalView:
        return self._actions(await self._review.applicability.confirm(proposal_id, command))

    async def _verify_record(self, record: ProposalRecord) -> ArchitectureModel:
        decoded: DecodedModel = self.codec.decode(record.base_json)
        if decoded.model is None:
            raise ProposalFailure(ProposalErrorCode.SNAPSHOT_CORRUPT, "Сохранённая база недоступна")
        await self.preflight.verify(decoded.model)
        return decoded.model

    async def start(self, chat_id: UUID, command: StartProposal) -> ProposalReceipt:
        ensure_can_write(self.actor)
        digest: str = command_digest(self.actor.id, self.actor.task_id, chat_id, "start", command)
        store: ProposalStore
        async with self.context.open() as store:
            await store.chat(chat_id)
            replay: ProposalReceipt | None = await store.replay(command.operation_id, digest)
        if replay is not None:
            return replay
        if command.expected_base_head is None:
            raise ProposalBaseChanged()
        base: VerifiedProposalBase = await self.preflight.load(
            command.expected_version,
            command.expected_digest,
            EntityRevision(command.requirement_id, command.requirement_revision),
            command.view_id,
        )
        if (
            command.expected_base_head != base.pins.effective_base_head
            or command.expected_observed_head != base.pins.observed_head
        ):
            raise ProposalBaseChanged()
        context: DesignContext = build_context(
            base.model,
            EntityRevision(command.requirement_id, command.requirement_revision),
            command.view_id,
            command.request_text,
            command.feedback,
            command.design_scope,
        )
        context = focus_data_subject(context, command.data_subject_id)
        context = focus_interaction_subject(context, command.interaction_subject_id)
        context = await self._revision_context(chat_id, command, context)
        if command.source_sketch_id is not None:
            sketch: SketchView = await self.preflight.load_sketch(command.source_sketch_id)
            context = attach_sketch(context, sketch, chat_id, base.pins.digest)
        record: ProposalRecord = self._record(chat_id, command, base, context)
        result: ProposalReceipt
        created: bool
        async with (
            self.runtime.repository_lock.acquire(self.task.scope.repository_id),
            self.context.open() as store,
        ):
            # Match publication's repository → workspace → draft lock order.
            await store.lock_commands()
            replay = await store.replay(command.operation_id, digest)
            if replay is not None:
                return replay
            await self.preflight.verify_admission(store.architecture, base.pins)
            result, created = await store.claim(record, digest)
        if created:
            self.runtime.executor.submit(
                record.view.proposal_id, partial(self._generate, record, context)
            )
        return result

    async def _revision_context(
        self, chat_id: UUID, command: StartProposal, current: DesignContext
    ) -> DesignContext:
        if command.parent_proposal_id is None or command.feedback is None:
            return current
        store: ProposalStore
        async with self.context.open() as store:
            parent: ProposalRecord = await store.get(command.parent_proposal_id)
        require_revision_parent(parent, chat_id, command)
        parent_model: ArchitectureModel = await self._verify_record(parent)
        require_current_source_coverage(parent_model, current.model)
        return attach_previous_proposal(
            current, previous_proposal(parent, current, command.feedback)
        )

    def _record(
        self,
        chat_id: UUID,
        command: StartProposal,
        base: VerifiedProposalBase,
        context: DesignContext,
    ) -> ProposalRecord:
        proposal_id: UUID = uuid4()
        requirement: Requirement = next(
            item for item in base.model.requirements if item.id == command.requirement_id
        )
        identity: ProposalIdentity = ProposalIdentity(
            design_scope=command.design_scope,
            data_subject_id=command.data_subject_id,
            interaction_subject_id=command.interaction_subject_id,
            proposal_id=proposal_id,
            message_id=proposal_id,
            task_id=self.actor.task_id,
            chat_id=chat_id,
            parent_proposal_id=command.parent_proposal_id,
            request_text=command.request_text,
            author_name=self.actor.name,
            created_at=datetime.now(UTC),
            feedback=command.feedback,
            source_sketch_id=command.source_sketch_id,
        )
        basis: ProposalBasis = ProposalBasis(
            base_version=base.pins.version,
            base_digest=base.pins.digest,
            base_head=base.pins.effective_base_head,
            observed_head=base.pins.observed_head,
            input_digest=context.input_digest,
            requirement=requirement_view(requirement),
            view_id=command.view_id,
        )
        view: ProposalView = ProposalView.started(
            identity, basis, context.coverage, self.runtime.profile_json
        )
        return ProposalRecord(
            view,
            command,
            self.codec.encode(base.model),
            TypeAdapter(ProposalBasePins).dump_json(base.pins).decode(),
            context.manifest_json,
            generation_snapshot(context, self.runtime.profile, self.runtime.profile_json),
            datetime.now(UTC) + timedelta(seconds=self.runtime.deadline_seconds),
        )

    async def _generate(self, record: ProposalRecord, context: DesignContext) -> None:
        remaining: float = max(0, (record.deadline - datetime.now(UTC)).total_seconds())
        budget: ExecutionBudget = ExecutionBudget(
            self.runtime.max_total_requests,
            monotonic() + remaining,
            self.runtime.request_timeout,
            self.runtime.network_retries,
            self.runtime.correction_retries,
        )
        status: ProposalStatus = ProposalStatus.FAILED
        diagnostic: str
        try:
            await self.runtime.execution.run(
                partial(self._run_generation, record, context, budget), deadline=budget.deadline
            )
            return
        except StructuredGenerationFailure as error:
            diagnostic = error.reason.value
        except TimeoutError:
            diagnostic = DEADLINE_EXCEEDED
        except asyncio.CancelledError:
            status = ProposalStatus.INTERRUPTED
            diagnostic = "execution_interrupted"
        # pylint: disable-next=broad-exception-caught
        except Exception as error:  # noqa: BLE001 - terminalize unexpected background errors.
            log_proposal_failure(logger, error, record.view.proposal_id)
            diagnostic = "proposal_execution_failed"
        await self.runtime.execution.run(
            partial(
                self.runtime.executor.retry_persistence,
                partial(self._persist_failure, record.view.proposal_id, status, diagnostic),
            ),
            timeout=5,
        )

    async def _run_generation(
        self, record: ProposalRecord, context: DesignContext, budget: ExecutionBudget
    ) -> None:
        result: ProposalRecord = await self._generate_result(record, context, budget)
        budget.check()
        await self.runtime.executor.retry_persistence(partial(self._persist_result, result))

    async def _persist_result(self, result: ProposalRecord) -> None:
        store: ProposalStore
        async with self.context.open() as store:
            await store.finish(result)

    async def _persist_failure(
        self, proposal_id: UUID, status: ProposalStatus, diagnostic: str
    ) -> None:
        store: ProposalStore
        async with self.context.open() as store:
            await store.fail(proposal_id, status, diagnostic)

    async def _generate_result(
        self, record: ProposalRecord, context: DesignContext, budget: ExecutionBudget
    ) -> ProposalRecord:
        response: DesignResponse = await self._generate_with_capacity(context, budget)
        candidate: DesignPreview = preview(
            context,
            response,
            record.view.proposal_id,
            self.codec,
        )
        candidate = await self.runtime.executor.retry_persistence(
            partial(self._validate_preview, candidate)
        )
        view: ProposalView = preview_view(
            record.view, response, candidate, record.pins_json, context
        )
        try:
            await self.runtime.executor.retry_persistence(partial(self._current_base, record))
        except ArchitectureFailure as error:
            if view.status == ProposalStatus.READY:
                view = view.with_status(
                    ProposalStatus.STALE, diagnostics=(*view.diagnostics, error.code)
                )
        return replace(
            record,
            view=view,
            candidate_json=self.codec.encode(candidate.candidate)
            if candidate.candidate is not None
            else None,
            response_json=response.model_dump_json(),
        )

    async def _generate_with_capacity(
        self, context: DesignContext, budget: ExecutionBudget
    ) -> DesignResponse:
        async with self.runtime.capacity.hold():
            budget.check()
            return await self.runtime.agent.design(context, self.runtime.profile, budget)

    async def _validate_preview(self, candidate: DesignPreview) -> DesignPreview:
        if candidate.candidate is None:
            return candidate
        store: ProposalStore
        async with self.context.open() as store:
            issues: tuple[
                ValidationIssue, ...
            ] = await store.architecture.validate_registered_revisions(
                self.task.scope.workspace_id, candidate.candidate
            )
        return (
            replace(
                candidate,
                status=DesignPreviewStatus.INVALID,
                diagnostics=(*candidate.diagnostics, *issues),
            )
            if issues
            else candidate
        )

    async def decide(
        self, proposal_id: UUID, action: ProposalAction, command: ProposalCommand
    ) -> ProposalReceipt:
        ensure_can_write(self.actor)
        store: ProposalStore
        async with self.context.open() as store:
            await store.lock_commands()
            record: ProposalRecord = await store.get(proposal_id, lock=True)
            digest: str = command_digest(
                self.actor.id,
                self.actor.task_id,
                record.view.chat_id,
                f"{action}/{proposal_id}",
                command,
            )
            replay: ProposalReceipt | None = await store.replay(command.operation_id, digest)
            if replay is not None:
                return replay
            if (
                record.view.base_version != command.expected_version
                or record.view.review_digest != command.expected_review_digest
            ):
                raise ProposalFailure(
                    ProposalErrorCode.REVIEW_CONFLICT,
                    "Откройте точную карточку предложения ещё раз",
                )
            if action == ProposalAction.REJECT and not command.reason:
                raise ProposalReasonRequired()
            status: ProposalStatus = require_transition(record.view.status, action)
            audit: ProposalDecisionAudit = ProposalDecisionAudit(
                reason=command.reason,
                decision_actor_id=self.actor.id,
                decision_actor_name=self.actor.name,
                decided_at=datetime.now(UTC),
            )
            view: ProposalView = record.view.with_decision(status, audit)
            await store.decision(view, command.operation_id, digest, action)
        if action == ProposalAction.CANCEL:
            self.runtime.executor.cancel(proposal_id)
        return proposal_receipt(view)
