from datetime import UTC, datetime
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.chat_errors import DiscussionStateConflict
from solution_architect_ai.application.internal.agents.requirement_refinement_agent import (
    RefinementInput,
    RequirementRefinementAgent,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    require_clarification_writer,
)
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    source_versions,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    AcceptRefinement,
    PrepareRefinement,
    RefinementAction,
    RefinementBasis,
    RefinementContent,
    RefinementEvent,
    RefinementReview,
    RefineRequirement,
    RejectRefinement,
    RequirementRefinement,
)
from solution_architect_ai.application.protocols.outbound.requirement_refinement_protocols import (
    RequirementRefinementStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService


def check_refinement(review: RefinementReview, command: RefinementAction) -> None:
    if review.version != command.expected_version:
        raise DiscussionStateConflict("refinement_review_changed")
    if isinstance(command, PrepareRefinement):
        if review.last_message_id is None or command.last_message_id != review.last_message_id:
            raise DiscussionStateConflict("discussion_changed")
    else:
        if (
            not review.events
            or review.events[-1].status != "proposed"
            or review.events[-1].proposal_id != command.proposal_id
        ):
            raise DiscussionStateConflict("refinement_review_changed")
        if isinstance(command, RejectRefinement):
            return
        if not review.current:
            raise DiscussionStateConflict("refinement_basis_changed")
    if not review.basis.sources_current:
        raise DiscussionStateConflict("refinement_basis_changed")


class RequirementRefinementService:
    def __init__(
        self,
        refinements: StoreContext[RequirementRefinementStore],
        actor: ActorContext,
        agent: RequirementRefinementAgent,
        clarifications: ClarificationService,
    ) -> None:
        self.refinements: StoreContext[RequirementRefinementStore] = refinements
        self.actor: ActorContext = actor
        self.agent: RequirementRefinementAgent = agent
        self.clarifications: ClarificationService = clarifications

    async def _review(
        self, store: RequirementRefinementStore, chat_id: UUID, *, lock: bool = False
    ) -> tuple[RefinementReview, list[MessageView]]:
        basis: RefinementBasis = await store.basis(chat_id, lock=lock)
        events: list[RefinementEvent] = await store.events(chat_id)
        messages: list[MessageView] = await store.messages(chat_id)
        ids: tuple[UUID, ...] = tuple(message.id for message in messages)
        last: RefinementEvent | None = events[-1] if events else None
        return RefinementReview(
            version=len(events),
            basis=basis,
            events=events,
            history=await store.history(basis.analysis.run_id, basis.requirement_id),
            current=basis.sources_current
            and (last is None or (last.basis == basis and last.message_ids == ids)),
            last_message_id=ids[-1] if ids else None,
        ), messages

    async def get(self, chat_id: UUID) -> RefinementReview:
        store: RequirementRefinementStore
        async with self.refinements.open() as store:
            review: RefinementReview
            review, _messages = await self._review(store, chat_id)
            return review

    async def latest(self, run_id: UUID, requirement_id: UUID) -> RequirementRefinement | None:
        store: RequirementRefinementStore
        async with self.refinements.open() as store:
            return await store.latest(run_id, requirement_id)

    async def execute(self, chat_id: UUID, command: RefinementAction) -> RefinementEvent:
        require_clarification_writer(self.actor)
        store: RequirementRefinementStore
        async with self.refinements.open() as store:
            replay: RefinementEvent | None = await store.replay(chat_id, command)
            if replay is not None:
                return replay
            initial: RefinementReview
            messages: list[MessageView]
            initial, messages = await self._review(store, chat_id)
            check_refinement(initial, command)
        if not isinstance(command, RejectRefinement):
            await self.clarifications.verify_versions(source_versions(initial.basis.sources))
        content: RefinementContent | None = None
        if isinstance(command, PrepareRefinement):
            content = await self.agent.prepare(
                RefinementInput(basis=initial.basis, messages=messages, history=initial.events)
            )
        async with self.refinements.open() as store:
            replay = await store.replay(chat_id, command)
            if replay is not None:
                return replay
            review: RefinementReview
            review, current_messages = await self._review(store, chat_id, lock=True)
            check_refinement(review, command)
            if not isinstance(command, RejectRefinement) and (
                review.basis != initial.basis or current_messages != messages
            ):
                raise DiscussionStateConflict("refinement_basis_changed")
            event: RefinementEvent = await self._transition(
                store, chat_id, review, messages, command, content
            )
            await store.append(chat_id, command, event)
            return event

    async def _transition(
        self,
        store: RequirementRefinementStore,
        chat_id: UUID,
        review: RefinementReview,
        messages: list[MessageView],
        command: RefinementAction,
        generated: RefinementContent | None,
    ) -> RefinementEvent:
        last: RefinementEvent | None = review.events[-1] if review.events else None
        content: RefinementContent
        if isinstance(command, PrepareRefinement):
            if generated is None:
                raise DiscussionStateConflict("refinement_generation_failed")
            content = generated
        elif isinstance(command, RefineRequirement):
            content = command.content
        elif last is not None:
            content = last.content
        else:
            raise DiscussionStateConflict("refinement_review_changed")
        at: datetime = datetime.now(UTC)
        receipt: RequirementRefinement | None = None
        if isinstance(command, AcceptRefinement):
            previous: RequirementRefinement | None = await store.latest(
                review.basis.analysis.run_id, review.basis.requirement_id
            )
            receipt = RequirementRefinement(
                id=uuid4(),
                task_id=self.actor.task_id,
                chat_id=chat_id,
                revision=previous.revision + 1 if previous else 1,
                basis=review.basis,
                content=content,
                operation_id=command.operation_id,
                author_id=self.actor.id,
                author=self.actor.name,
                created_at=at,
            )
        return RefinementEvent(
            operation_id=command.operation_id,
            author_id=self.actor.id,
            author=self.actor.name,
            created_at=at,
            version=review.version + 1,
            proposal_id=uuid4()
            if isinstance(command, (PrepareRefinement, RefineRequirement))
            else command.proposal_id,
            status="accepted"
            if receipt
            else "rejected"
            if isinstance(command, RejectRefinement)
            else "proposed",
            basis=last.basis if isinstance(command, RejectRefinement) and last else review.basis,
            message_ids=tuple(message.id for message in messages),
            content=content,
            reason=command.reason if isinstance(command, RejectRefinement) else None,
            receipt=receipt,
            origin="model"
            if isinstance(command, PrepareRefinement)
            else "architect"
            if isinstance(command, RefineRequirement)
            else last.origin
            if last
            else "architect",
            model_name=self.agent.generation.model_name
            if isinstance(command, PrepareRefinement)
            else None,
        )
