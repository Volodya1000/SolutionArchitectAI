import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256
from time import monotonic
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.architecture.design_context import build_context
from solution_architect_ai.application.internal.architecture.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposal_lifecycle import (
    command_digest,
    proposal_actions,
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposal_mapping import (
    preview_view,
    requirement_view,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalBasePins,
    ProposalPreflight,
    VerifiedProposalBase,
    require_same_proposal_base,
)
from solution_architect_ai.application.internal.architecture.proposal_runtime import ProposalRuntime
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalCommand,
    ProposalRequirement,
    ProposalView,
    ProposalViewChoice,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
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


class ProposalService:
    def __init__(
        self,
        context: StoreContext[ProposalStore],
        preflight: ProposalPreflight,
        task: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        runtime: ProposalRuntime,
    ) -> None:
        self.context: StoreContext[ProposalStore] = context
        self.preflight: ProposalPreflight = preflight
        self.runtime: ProposalRuntime = runtime
        self.actor: ActorContext = task.actor
        self._task: ArchitectureTaskContext = task
        self._codec: ArchitectureCodec = codec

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
                self._requirement_choice(base.model, item)
                for item in base.model.requirements
                if EntityRevision(item.id, item.revision) in refs
            ),
            views=tuple(
                ProposalViewChoice(id=item.id, name=item.name) for item in base.model.views
            ),
        )

    @staticmethod
    def _requirement_choice(
        model: ArchitectureModel, requirement: Requirement
    ) -> ProposalRequirement:
        blockers: tuple[str, ...] = (
            ()
            if model.analysis is None
            else tuple(
                f"{question.text} — {question.dependent_decision}"
                for question in model.analysis.questions
                if question.status == "open" and requirement.id in question.requirement_ids
            )
        )
        return requirement_view(requirement).model_copy(update={"blockers": blockers})

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.messages(chat_id)

    async def get(self, proposal_id: UUID) -> ProposalView:
        store: ProposalStore
        async with self.context.open() as store:
            record: ProposalRecord = await store.get(proposal_id)
        await self._verify_record(record)
        view: ProposalView = record.view
        if view.status == "ready":
            try:
                await self._current_base(record)
            except ArchitectureFailure as error:
                view = view.model_copy(
                    update={"status": "stale", "diagnostics": (*view.diagnostics, error.code)}
                )
        return self._actions(view)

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
        return view.model_copy(
            update={"actions": proposal_actions(view.status, write=self.actor.can_write)}
        )

    async def _verify_record(self, record: ProposalRecord) -> ArchitectureModel:
        decoded: DecodedModel = self._codec.decode(record.base_json)
        if decoded.model is None:
            raise ArchitectureFailure("proposal_snapshot_corrupt", "Сохранённая база недоступна")
        await self.preflight.verify(decoded.model)
        return decoded.model

    async def start(self, chat_id: UUID, command: StartProposal) -> ProposalView:
        ensure_can_write(self.actor)
        digest: str = command_digest(self.actor.id, self.actor.task_id, chat_id, "start", command)
        store: ProposalStore
        async with self.context.open() as store:
            await store.chat(chat_id)
            replay: ProposalView | None = await store.replay(command.operation_id, digest)
        if replay is not None:
            return await self.get(replay.proposal_id)
        base: VerifiedProposalBase = await self.preflight.load(
            command.expected_version,
            command.expected_digest,
            EntityRevision(command.requirement_id, command.requirement_revision),
            command.view_id,
        )
        context: DesignContext = build_context(
            base.model,
            EntityRevision(command.requirement_id, command.requirement_revision),
            command.view_id,
            command.request_text,
            command.feedback,
        )
        record: ProposalRecord = self._record(chat_id, command, base, context)
        async with self.context.open() as store:
            current: DraftRevision | None = await store.architecture.current(
                self.actor.task_id, lock=True
            )
            if (
                current is None
                or current.version != command.expected_version
                or sha256((current.canonical_json or "").encode("utf-8")).hexdigest()
                != command.expected_digest
            ):
                raise ArchitectureFailure(
                    "proposal_base_changed", "База изменилась. Выберите актуальную редакцию."
                )
            result: ProposalView
            created: bool
            result, created = await store.claim(record, digest)
        if created:
            self.runtime.executor.submit(
                record.view.proposal_id, partial(self._generate, record, context)
            )
        return self._actions(result)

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
        view: ProposalView = ProposalView(
            proposal_id=proposal_id,
            message_id=proposal_id,
            task_id=self.actor.task_id,
            chat_id=chat_id,
            parent_proposal_id=command.parent_proposal_id,
            request_text=command.request_text,
            status="running",
            base_version=base.pins.version,
            base_digest=base.pins.digest,
            base_head=base.pins.effective_base_head,
            observed_head=base.pins.observed_head,
            input_digest=context.input_digest,
            requirement=requirement_view(requirement),
            view_id=command.view_id,
            author_name=self.actor.name,
            created_at=datetime.now(UTC),
            feedback=command.feedback,
            diagnostics=context.coverage,
            coverage=context.coverage,
            model_profile=self.runtime.profile_json,
        )
        return ProposalRecord(
            view,
            command,
            self._codec.encode(base.model),
            TypeAdapter(ProposalBasePins).dump_json(base.pins).decode(),
            context.manifest_json,
            self.runtime.profile_json,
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
        result: ProposalRecord
        try:
            result = await self._generate_result(record, context, budget)
            budget.check()
        except StructuredGenerationFailure as error:
            result = replace(
                record,
                view=record.view.model_copy(
                    update={"status": "failed", "diagnostics": (error.reason.value,)}
                ),
            )
        except (TimeoutError, asyncio.CancelledError) as error:
            result = replace(
                record,
                view=record.view.model_copy(
                    update={
                        "status": "interrupted"
                        if isinstance(error, asyncio.CancelledError)
                        else "failed",
                        "diagnostics": (
                            "execution_interrupted"
                            if isinstance(error, asyncio.CancelledError)
                            else "deadline_exceeded",
                        ),
                    }
                ),
            )
        store: ProposalStore
        async with self.context.open() as store:
            await store.finish(result)

    async def _generate_result(
        self, record: ProposalRecord, context: DesignContext, budget: ExecutionBudget
    ) -> ProposalRecord:
        response: DesignResponse = await self.runtime.execution.run(
            partial(self._generate_with_capacity, context, budget), deadline=budget.deadline
        )
        candidate: DesignPreview = await self._validate_preview(
            preview(
                context,
                response,
                record.view.proposal_id,
                self._codec,
            )
        )
        view: ProposalView = preview_view(
            record.view, response, candidate, record.pins_json, context
        )
        try:
            await self._current_base(record)
        except ArchitectureFailure as error:
            if view.status == "ready":
                view = view.model_copy(
                    update={"status": "stale", "diagnostics": (*view.diagnostics, error.code)}
                )
        return replace(
            record,
            view=view,
            candidate_json=self._codec.encode(candidate.candidate)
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
                self._task.binding.workspace_id, candidate.candidate
            )
        return (
            replace(candidate, status="invalid", diagnostics=(*candidate.diagnostics, *issues))
            if issues
            else candidate
        )

    async def decide(
        self, proposal_id: UUID, action: str, command: ProposalCommand
    ) -> ProposalView:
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
            replay: ProposalView | None = await store.replay(command.operation_id, digest)
            if replay is not None:
                return self._actions(replay)
            if (
                record.view.base_version != command.expected_version
                or record.view.review_digest != command.expected_review_digest
            ):
                raise ArchitectureFailure(
                    "proposal_review_conflict", "Откройте точную карточку предложения ещё раз"
                )
            if action == "reject" and not command.reason:
                raise ArchitectureFailure(
                    "proposal_reason_required", "Укажите причину отклонения", status_code=422
                )
            status: str = require_transition(record.view.status, action)
            view: ProposalView = record.view.model_copy(
                update={
                    "status": status,
                    "reason": command.reason,
                    "decision_actor_id": self.actor.id,
                    "decision_actor_name": self.actor.name,
                    "decided_at": datetime.now(UTC),
                }
            )
            await store.decision(view, command.operation_id, digest, action)
        if action == "cancel":
            self.runtime.executor.cancel(proposal_id)
        return self._actions(view)
