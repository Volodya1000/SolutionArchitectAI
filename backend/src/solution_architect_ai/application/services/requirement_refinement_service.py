from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.chat_errors import DiscussionStateConflict
from solution_architect_ai.application.errors.requirement_refinement_errors import (
    RefinementConflictCode,
)
from solution_architect_ai.application.internal.agents.requirement_refinement_agent import (
    RequirementRefinementAgent,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    require_clarification_writer,
)
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    source_versions,
)
from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementInput,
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


def selected_refinement(review: RefinementReview, proposal_id: UUID) -> RefinementEvent:
    if not review.events:
        raise DiscussionStateConflict(RefinementConflictCode.REVIEW_CHANGED)
    last: RefinementEvent = review.events[-1]
    if last.status != "proposed" or last.proposal_id != proposal_id:
        raise DiscussionStateConflict(RefinementConflictCode.REVIEW_CHANGED)
    return last


def check_refinement(review: RefinementReview, command: RefinementAction) -> None:
    if review.version != command.expected_version:
        raise DiscussionStateConflict(RefinementConflictCode.REVIEW_CHANGED)
    if isinstance(command, PrepareRefinement):
        check_preparation(review, command)
        return
    selected_refinement(review, command.proposal_id)
    if isinstance(command, RejectRefinement):
        return
    if not review.current or not review.basis.sources_current:
        raise DiscussionStateConflict(RefinementConflictCode.BASIS_CHANGED)


def check_preparation(review: RefinementReview, command: PrepareRefinement) -> None:
    if review.last_message_id is None or command.last_message_id != review.last_message_id:
        raise DiscussionStateConflict("discussion_changed")
    if not review.basis.sources_current:
        raise DiscussionStateConflict(RefinementConflictCode.BASIS_CHANGED)


def proposed_content(
    review: RefinementReview, command: RefinementAction, generated: RefinementContent | None
) -> RefinementContent:
    if isinstance(command, PrepareRefinement):
        if generated is None:
            raise DiscussionStateConflict(RefinementConflictCode.GENERATION_FAILED)
        return generated
    if isinstance(command, RefineRequirement):
        return command.content
    return selected_refinement(review, command.proposal_id).content


def review_status(command: RefinementAction) -> Literal["proposed", "accepted", "rejected"]:
    if isinstance(command, AcceptRefinement):
        return "accepted"
    if isinstance(command, RejectRefinement):
        return "rejected"
    return "proposed"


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

    async def list_current(self, run_id: UUID) -> list[RequirementRefinement]:
        store: RequirementRefinementStore
        async with self.refinements.open() as store:
            return await store.list_current(run_id)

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
            await self.clarifications.verify_versions(
                source_versions(
                    [
                        *initial.basis.sources,
                        *(
                            source
                            for anchor in initial.basis.related_refinements
                            for source in anchor.source_versions
                        ),
                    ]
                )
            )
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
                raise DiscussionStateConflict(RefinementConflictCode.BASIS_CHANGED)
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
        content: RefinementContent = proposed_content(review, command, generated)
        at: datetime = datetime.now(UTC)
        receipt: RequirementRefinement | None = None
        if isinstance(command, AcceptRefinement):
            receipt = await self._receipt(store, chat_id, review, command, content, at)
        origin: Literal["model", "architect"] = "architect"
        model_name: str | None = None
        if last is not None:
            origin, model_name = last.origin, last.model_name
        if isinstance(command, PrepareRefinement):
            origin, model_name = "model", self.agent.generation.model_name
        if isinstance(command, RefineRequirement):
            origin, model_name = "architect", None
        return RefinementEvent(
            operation_id=command.operation_id,
            author_id=self.actor.id,
            author=self.actor.name,
            created_at=at,
            version=review.version + 1,
            proposal_id=uuid4()
            if isinstance(command, (PrepareRefinement, RefineRequirement))
            else command.proposal_id,
            status=review_status(command),
            basis=last.basis if isinstance(command, RejectRefinement) and last else review.basis,
            message_ids=tuple(message.id for message in messages),
            content=content,
            reason=command.reason if isinstance(command, RejectRefinement) else None,
            receipt=receipt,
            origin=origin,
            model_name=model_name,
        )

    async def _receipt(
        self,
        store: RequirementRefinementStore,
        chat_id: UUID,
        review: RefinementReview,
        command: AcceptRefinement,
        content: RefinementContent,
        at: datetime,
    ) -> RequirementRefinement:
        previous: RequirementRefinement | None = await store.latest(
            review.basis.analysis.run_id, review.basis.requirement_id
        )
        return RequirementRefinement(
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
