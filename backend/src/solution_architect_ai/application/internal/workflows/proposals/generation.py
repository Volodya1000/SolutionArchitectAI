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
)
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    focus_data_subject,
    focus_interaction_subject,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_generation_snapshot import (
    generation_snapshot,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    DEADLINE_EXCEEDED,
    command_digest,
    log_proposal_failure,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
    requirement_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_revision import (
    attach_previous_proposal,
    previous_proposal,
    require_current_source_coverage,
    require_revision_parent,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_runtime import (
    ProposalRuntime,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.architecture.sketches.sketch_proposal_context import (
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
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalBasis,
    ProposalIdentity,
    ProposalReceipt,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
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


class ProposalGenerationWorkflow:
    def __init__(
        self,
        context: StoreContext[ProposalStore],
        preflight: ProposalPreflight,
        runtime: ProposalRuntime,
        task: ArchitectureTaskContext[ArchitectureProposalReader],
        codec: ArchitectureCodec,
    ) -> None:
        self.context: StoreContext[ProposalStore] = context
        self.preflight: ProposalPreflight = preflight
        self.runtime: ProposalRuntime = runtime
        self.task: ArchitectureTaskContext[ArchitectureProposalReader] = task
        self.actor: ActorContext = task.actor
        self.codec: ArchitectureCodec = codec

    def cancel(self, proposal_id: UUID) -> None:
        self.runtime.executor.cancel(proposal_id)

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
        parent_model: ArchitectureModel = await self.preflight.verify_record(parent)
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
            ProposalState.from_view(view),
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
            await self.runtime.executor.retry_persistence(
                partial(self.preflight.current_base, record)
            )
        except ArchitectureFailure as error:
            if view.status == ProposalStatus.READY:
                view = view.with_status(
                    ProposalStatus.STALE, diagnostics=(*view.diagnostics, error.code)
                )
        return replace(
            record,
            state=record.state.finish_generation(view),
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
