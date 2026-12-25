import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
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
    attach_discussion,
    focus_data_subject,
    focus_interaction_subject,
)
from solution_architect_ai.application.internal.architecture.dialogue.amend import (
    amended_review,
    invalid,
)
from solution_architect_ai.application.internal.architecture.dialogue.candidate import (
    dialogue_preview,
)
from solution_architect_ai.application.internal.architecture.dialogue.connection_edit import (
    manual_connection_review,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import DialogueContext
from solution_architect_ai.application.internal.architecture.initial.candidate import (
    initial_preview,
)
from solution_architect_ai.application.internal.architecture.initial.connection_evidence import (
    proven_connections,
)
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    selected_design,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
)
from solution_architect_ai.application.internal.architecture.proposals.discussion_review import (
    compare_discussion,
)
from solution_architect_ai.application.internal.architecture.proposals.first_design_review import (
    DesignDiscussion,
    child_record,
    first_record,
    first_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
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
from solution_architect_ai.application.internal.models.design_routes import RoutedResponse
from solution_architect_ai.application.internal.models.dialogue import (
    DialogueResponse,
    DialogueReview,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
)
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.internal.workflows.design_diagnostics import (
    ProposalStage,
    ProposalTiming,
)
from solution_architect_ai.application.models.inbound.discussion_basis import DiscussionBasis
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesign,
    FirstDesignBasis,
    FirstReview,
    FirstSelection,
    PriorDesign,
    StartDialogue,
    StartFirstDesign,
)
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

    async def start(
        self, chat_id: UUID, command: StartProposal | StartFirstDesign | StartDialogue
    ) -> ProposalReceipt:
        ensure_can_write(self.actor)
        digest: str = command_digest(self.actor.id, self.actor.task_id, chat_id, "start", command)
        store: ProposalStore
        async with self.context.open() as store:
            await store.chat(chat_id)
            replay: ProposalReceipt | None = await store.replay(command.operation_id, digest)
        if replay is not None:
            return replay
        if isinstance(command, StartFirstDesign | StartDialogue):
            return await self._initial(chat_id, command, digest)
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
        if command.discussion is not None:
            approved: DiscussionBasis = await self.preflight.discussions.prepare(
                chat_id, command.discussion, base.model
            )
            context = attach_discussion(context, approved)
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
            if record.view.discussion is not None:
                await store.chat(chat_id, lock=True)
                await compare_discussion(store, record, lock=True)
            await self.preflight.verify_admission(store.architecture, base.pins)
            result, created = await store.claim(record, digest)
        if created:
            self.runtime.executor.submit(
                record.view.proposal_id, partial(self._generate, record, context)
            )
        return result

    async def _initial(
        self, chat_id: UUID, command: StartFirstDesign | StartDialogue, digest: str
    ) -> ProposalReceipt:
        base: VerifiedProposalBase = await self.preflight.initial_base(command)
        store: ProposalStore
        record: ProposalRecord
        context: FirstDesignContext
        selected: ProposalRecord | None
        record, context, selected = await self._prepare_initial(chat_id, command, base)
        receipt: ProposalReceipt
        created: bool
        async with (
            self.runtime.repository_lock.acquire(self.task.scope.repository_id),
            self.context.open() as store,
        ):
            await store.lock_commands()
            replay: ProposalReceipt | None = await store.replay(command.operation_id, digest)
            if replay is not None:
                return replay
            await self.preflight.verify_admission(store.architecture, base.pins)
            if (
                await self.preflight.verify_first_design(store.architecture, base.model, command)
                != base.mitigations
            ):
                raise ProposalBaseChanged()
            receipt, created = await store.claim(record, digest)
            if created and selected is not None and not await store.finish(selected):
                raise ProposalBaseChanged()
        if created and selected is None:
            self.runtime.executor.submit(
                record.view.proposal_id, partial(self._generate, record, context)
            )
        return receipt

    async def _prepare_initial(
        self, chat_id: UUID, command: StartFirstDesign | StartDialogue, base: VerifiedProposalBase
    ) -> tuple[ProposalRecord, FirstDesignContext, ProposalRecord | None]:
        context: FirstDesignContext
        selected: ProposalRecord | None = None
        record: ProposalRecord
        store: ProposalStore
        if isinstance(command, StartDialogue):
            return await self._prepare_dialogue(chat_id, command, base)
        if command.selection is None:
            record, context = first_record(
                DesignDiscussion(
                    self.actor,
                    chat_id,
                    previous=await self._previous_design(command, chat_id, base),
                ),
                command,
                base,
                self.runtime,
                codec=self.codec,
            )
        else:
            async with self.context.open() as store:
                parent: ProposalRecord = await store.get(command.selection.parent_id)
            if (
                not isinstance(parent.view.requirement, FirstDesignBasis)
                or not isinstance(parent.command, StartFirstDesign)
                or parent.command.replace_existing != command.replace_existing
            ):
                raise ProposalBaseChanged()
            context = first_context(base.model, base.mitigations, parent.view.requirement.previous)
            record = child_record(parent, self.actor, command, self.runtime.deadline_seconds)
            selected = await self._select(parent, record, chat_id, base, context, command.selection)
        return record, context, selected

    async def _prepare_dialogue(
        self, chat_id: UUID, command: StartDialogue, base: VerifiedProposalBase
    ) -> tuple[ProposalRecord, FirstDesignContext, ProposalRecord | None]:
        feedback: str | None = (
            "Состав и обоснование уточнил автор запроса"
            if command.adjustment
            else await self._feedback(command, chat_id, base)
        )
        record: ProposalRecord
        context: FirstDesignContext
        record, context = first_record(
            DesignDiscussion(self.actor, chat_id, feedback),
            command,
            base,
            self.runtime,
            codec=self.codec,
        )
        selected: ProposalRecord | None = None
        if command.adjustment:
            selected = await self._amend(command, record, context, base)
        elif command.connection_edit is not None:
            selected = await self._connection_edit(record, context)
        return record, context, selected

    async def _previous_design(
        self, command: StartFirstDesign, chat_id: UUID, base: VerifiedProposalBase
    ) -> PriorDesign | None:
        if not command.change:
            if command.replace_existing:
                return previous_design(base.model, command.request_text, "draft")
            return None
        store: ProposalStore
        async with self.context.open() as store:
            parent: ProposalRecord = await store.get(command.change.parent_id)
        if (
            not isinstance(parent.command, StartFirstDesign)
            or parent.command.replace_existing != command.replace_existing
            or parent.view.chat_id != chat_id
            or parent.view.status != ProposalStatus.READY
            or parent.view.review_digest != command.change.review_digest
        ):
            raise ProposalBaseChanged()
        return previous_design(
            validated_candidate(parent, base, self.codec),
            command.change.instruction,
            "proposal",
            replaces_draft=command.replace_existing,
        )

    async def _connection_edit(
        self, record: ProposalRecord, context: FirstDesignContext
    ) -> ProposalRecord:
        if not isinstance(context, DialogueContext):
            raise ProposalBaseChanged()
        review: DialogueReview = manual_connection_review(context, self.actor.id)
        selected: ProposalRecord = await self._first_result(record, context, review)
        if selected.view.status != ProposalStatus.READY:
            raise invalid(
                "Параметры не прошли проверку модели. " + " ".join(selected.view.diagnostics)
            )
        return selected

    async def _amend(
        self,
        command: StartDialogue,
        record: ProposalRecord,
        context: FirstDesignContext,
        base: VerifiedProposalBase,
    ) -> ProposalRecord:
        if (
            not command.adjustment
            or not command.parent_proposal_id
            or not isinstance(context, DialogueContext)
        ):
            raise ProposalBaseChanged()
        store: ProposalStore
        async with self.context.open() as store:
            parent: ProposalRecord = await store.get(command.parent_proposal_id)
        validate_parent(parent, command, record.view.chat_id)
        validated_candidate(parent, base, self.codec)
        previous: DialogueReview = DialogueReview.model_validate_json(parent.response_json or "")
        reply: DialogueReview = amended_review(context, previous, command.adjustment, self.actor.id)
        selected: ProposalRecord = await self._first_result(record, context, reply)
        if selected.view.status != ProposalStatus.READY:
            raise invalid(
                "Правка не прошла проверку модели. " + " ".join(selected.view.diagnostics)
            )
        return selected

    async def _feedback(
        self, command: StartDialogue, chat_id: UUID, base: VerifiedProposalBase
    ) -> str | None:
        if command.parent_proposal_id is None:
            return None
        store: ProposalStore
        async with self.context.open() as store:
            parent: ProposalRecord = await store.get(command.parent_proposal_id)
        validate_parent(parent, command, chat_id)
        if (
            parent.base_json != self.codec.encode(base.model)
            or parent.view.observed_head != base.pins.observed_head
        ):
            raise ProposalBaseChanged()
        return (
            f"Исходный запрос — {parent.view.request_text}\n"
            f"Предыдущий ответ — {parent.view.rationale or parent.view.question}\n"
            f"Замечание — {parent.view.reason or command.request_text}"
        )

    async def _select(
        self,
        parent: ProposalRecord,
        record: ProposalRecord,
        chat_id: UUID,
        base: VerifiedProposalBase,
        context: FirstDesignContext,
        selection: FirstSelection,
    ) -> ProposalRecord:
        previous: FirstReview | None = parent.view.first_design
        if (
            not previous
            or parent.view.status != ProposalStatus.READY
            or parent.view.chat_id != chat_id
            or parent.view.review_digest != selection.review_digest
        ):
            raise ProposalBaseChanged()
        validated_candidate(parent, base, self.codec)
        design: FirstDesign = selected_design(previous.design, selection, context)
        edited: set[str] = set(previous.edited) | {e.key for e in selection.edits}
        review: FirstReview = FirstReview(
            design=design,
            selection=selection,
            author_id=self.actor.id,
            edited=tuple(sorted(edited.intersection(selection.keep))),
            connections=tuple(c for c in previous.connections if c.call_key in selection.keep),
        )
        result: ProposalRecord = await self._first_result(record, context, review)
        if result.view.status != ProposalStatus.READY:
            raise ProposalBaseChanged()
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
            discussion=context.discussion,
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

    async def _generate(
        self, record: ProposalRecord, context: DesignContext | FirstDesignContext
    ) -> None:
        remaining: float = max(0, (record.deadline - datetime.now(UTC)).total_seconds())
        budget: ExecutionBudget = ExecutionBudget(
            self.runtime.max_total_requests,
            monotonic() + remaining,
            self.runtime.request_timeout,
            self.runtime.network_retries,
            self.runtime.correction_retries,
            proposal_id=record.view.proposal_id,
        )
        timing: ProposalTiming = ProposalTiming(budget, self.runtime.deadline_seconds)
        status: ProposalStatus = ProposalStatus.FAILED
        diagnostic: str
        try:
            saved: ProposalStatus | None = await self.runtime.execution.run(
                partial(self._run_generation, record, context, timing), deadline=budget.deadline
            )
            timing.finish(saved)
            return
        except StructuredGenerationFailure as error:
            diagnostic = error.safe_reason
        except TimeoutError:
            diagnostic = DEADLINE_EXCEEDED
        except asyncio.CancelledError:
            status = ProposalStatus.INTERRUPTED
            diagnostic = "execution_interrupted"
        # pylint: disable-next=broad-exception-caught
        except Exception as error:  # noqa: BLE001 - terminalize unexpected background errors.
            log_proposal_failure(logger, error, record.view.proposal_id)
            diagnostic = "proposal_execution_failed"
        timing.finish(reason=diagnostic)
        await self.runtime.execution.run(
            partial(
                self.runtime.executor.retry_persistence,
                partial(self._persist_failure, record.view.proposal_id, status, diagnostic),
            ),
            timeout=5,
        )

    @asynccontextmanager
    async def _generation_slot(self, timing: ProposalTiming) -> AsyncGenerator[None]:
        async with self.runtime.capacity.hold():
            timing.budget.check()
            timing.advance(ProposalStage.GENERATOR)
            yield
        timing.advance(ProposalStage.PREVIEW)

    async def _run_generation(
        self,
        record: ProposalRecord,
        context: DesignContext | FirstDesignContext,
        timing: ProposalTiming,
    ) -> ProposalStatus | None:
        budget: ExecutionBudget = timing.budget
        result: ProposalRecord
        if isinstance(context, DialogueContext):
            async with self._generation_slot(timing):
                reply: DialogueResponse = await self.runtime.agent.dialogue(
                    context, self.runtime.profile, budget
                )
            result = await self._first_result(record, context, reply)
        elif isinstance(context, FirstDesignContext):
            async with self._generation_slot(timing):
                response: RoutedResponse = await self.runtime.agent.first_design(
                    context, self.runtime.profile, budget
                )
            parsed: FirstDesign | FirstDesignQuestion = response.unpack()
            result = await self._first_result(
                record,
                context,
                FirstReview(
                    design=parsed,
                    selection=None,
                    edited=(),
                    author_id=self.actor.id,
                    connections=proven_connections(context, parsed),
                )
                if isinstance(parsed, FirstDesign)
                else parsed,
            )
        else:
            async with self._generation_slot(timing):
                design: DesignResponse = await self.runtime.agent.design(
                    context, self.runtime.profile, budget
                )
            result = await self._generate_result(record, context, design)
        timing.advance(ProposalStage.VALIDATION)
        try:
            await self.runtime.executor.retry_persistence(
                partial(self.preflight.current_base, record)
            )
        except ArchitectureFailure as error:
            if result.view.status == ProposalStatus.READY:
                result = result.with_view(
                    result.view.with_status(
                        ProposalStatus.STALE, diagnostics=(*result.view.diagnostics, error.code)
                    )
                )
        budget.check()
        timing.advance(ProposalStage.PERSISTENCE)
        written: bool = await self.runtime.executor.retry_persistence(
            partial(self._persist_result, result)
        )
        return result.view.status if written else None

    async def _persist_result(self, result: ProposalRecord) -> bool:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.finish(result)

    async def _persist_failure(
        self, proposal_id: UUID, status: ProposalStatus, diagnostic: str
    ) -> None:
        store: ProposalStore
        async with self.context.open() as store:
            await store.fail(proposal_id, status, diagnostic)

    async def _first_result(
        self,
        record: ProposalRecord,
        context: FirstDesignContext,
        result: FirstReview | FirstDesignQuestion | DialogueResponse,
    ) -> ProposalRecord:
        candidate: DesignPreview
        if isinstance(context, DialogueContext) and isinstance(result, DialogueResponse):
            candidate = dialogue_preview(context, result, record.view.proposal_id, self.codec)
        elif isinstance(result, FirstReview):
            candidate = initial_preview(context, record.view, result, self.codec)
        else:
            candidate = DesignPreview(DesignPreviewStatus.NEEDS_INPUT)
        candidate = await self.runtime.executor.retry_persistence(
            partial(self._validate_preview, candidate)
        )
        view: ProposalView = first_view(record, context, result, candidate)
        return replace(
            record,
            state=record.state.finish_generation(view),
            candidate_json=self.codec.encode(candidate.candidate) if candidate.candidate else None,
            response_json=result.model_dump_json(),
        )

    async def _generate_result(
        self, record: ProposalRecord, context: DesignContext, response: DesignResponse
    ) -> ProposalRecord:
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
        return replace(
            record,
            state=record.state.finish_generation(view),
            candidate_json=self.codec.encode(candidate.candidate)
            if candidate.candidate is not None
            else None,
            response_json=response.model_dump_json(),
        )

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


def validate_parent(parent: ProposalRecord, command: StartDialogue, chat_id: UUID) -> None:
    if (
        not isinstance(parent.command, StartDialogue)
        or (command.adjustment is not None and parent.command.connection_edit is not None)
        or parent.view.chat_id != chat_id
        or parent.view.base_digest != command.expected_digest
    ):
        raise ProposalBaseChanged()
    validate_revision_status(parent, command)
    if parent.command.focus != command.focus:
        raise ProposalBaseChanged()
    if parent.command.intent != command.intent and parent.view.status != ProposalStatus.NEEDS_INPUT:
        raise ProposalBaseChanged()


def validate_revision_status(parent: ProposalRecord, command: StartDialogue) -> None:
    if command.adjustment:
        if (
            parent.view.status != ProposalStatus.READY
            or parent.view.review_digest != command.adjustment.review_digest
        ):
            raise ProposalBaseChanged()
    elif parent.view.status not in {ProposalStatus.REJECTED, ProposalStatus.NEEDS_INPUT}:
        raise ProposalBaseChanged()
