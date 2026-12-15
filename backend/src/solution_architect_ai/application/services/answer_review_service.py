from datetime import UTC, datetime
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.agents.answer_agent import (
    AnswerAgent,
    AnswerCandidate,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    require_clarification_writer,
)
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    source_versions,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerAction,
    AnswerEvent,
    AnswerProposal,
    AnswerReview,
    AppliedAnswer,
    MoreInformation,
    PrepareAnswer,
    RefineAnswer,
    RejectAnswer,
    RejectedAnswer,
    ReviewEvent,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.application.protocols.outbound.answer_review_protocols import (
    AnswerReviewStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService


def check_conversation(context: ReviewContext, last: AnswerEvent | None, message: UUID) -> None:
    if isinstance(last, (MoreInformation, AnswerProposal)) and last.message_ids[-1] == message:
        raise Conflict("new_message_required")
    if not context.messages or message != context.messages[-1].id:
        raise Conflict("discussion_changed")


def check_messages(context: ReviewContext, proposal: AnswerProposal) -> None:
    if tuple(m.id for m in context.messages) != proposal.message_ids:
        raise Conflict("discussion_changed")


def selected_proposal(last: AnswerEvent | None, proposal_id: UUID) -> AnswerProposal:
    if not isinstance(last, AnswerProposal) or last.proposal_id != proposal_id:
        raise Conflict("answer_review_changed")
    return last


def check_review(context: ReviewContext, command: AnswerAction) -> None:
    last: AnswerEvent | None = context.events[-1] if context.events else None
    if command.expected_version != len(context.events) or isinstance(last, AppliedAnswer):
        raise Conflict("answer_review_changed")
    if isinstance(command, PrepareAnswer):
        check_conversation(context, last, command.last_message_id)
    else:
        proposal: AnswerProposal = selected_proposal(last, command.proposal_id)
        if isinstance(command, RejectAnswer):
            return
        check_messages(context, proposal)
    if not context.current:
        raise Conflict("stale_question_revision")


class AnswerReviewService:
    def __init__(
        self,
        reviews: StoreContext[AnswerReviewStore],
        clarifications: ClarificationService,
        actor: ActorContext,
        agent: AnswerAgent,
    ) -> None:
        self.reviews: StoreContext[AnswerReviewStore] = reviews
        self.clarifications: ClarificationService = clarifications
        self.actor: ActorContext = actor
        self.agent: AnswerAgent = agent

    async def get(self, chat_id: UUID) -> AnswerReview:
        store: AnswerReviewStore
        async with self.reviews.open() as store:
            return (await store.context(chat_id)).view()

    async def execute(self, chat_id: UUID, command: AnswerAction) -> AnswerEvent:
        require_clarification_writer(self.actor)
        store: AnswerReviewStore
        async with self.reviews.open() as store:
            previous: AnswerEvent | None = await store.replay(chat_id, command)
            if previous is not None:
                return previous
            initial: ReviewContext = await store.context(chat_id)
            check_review(initial, command)
        if not isinstance(command, RejectAnswer):
            await self.clarifications.verify_versions(source_versions(initial.sources))
        candidate: AnswerCandidate | None = (
            await self.agent.prepare(initial) if isinstance(command, PrepareAnswer) else None
        )
        async with self.reviews.open() as store:
            previous = await store.replay(chat_id, command)
            if previous is not None:
                return previous
            context: ReviewContext = await store.context(chat_id, lock=True)
            check_review(context, command)
            if initial.messages != context.messages and not isinstance(command, RejectAnswer):
                raise Conflict("discussion_changed")
            event: AnswerEvent = await self._transition(store, context, command, candidate)
            store.append(chat_id, command, event)
            return event

    async def _transition(
        self,
        store: AnswerReviewStore,
        context: ReviewContext,
        command: AnswerAction,
        candidate: AnswerCandidate | None,
    ) -> AnswerEvent:
        audit: ReviewEvent = ReviewEvent(
            operation_id=command.operation_id,
            version=command.expected_version + 1,
            author_id=self.actor.id,
            author=self.actor.name,
            created_at=datetime.now(UTC),
        )
        if isinstance(command, RejectAnswer):
            return RejectedAnswer(
                **audit.model_dump(), proposal_id=command.proposal_id, reason=command.reason
            )
        if isinstance(command, (PrepareAnswer, RefineAnswer)):
            return self._propose(context, command, audit, candidate)
        proposal: AnswerProposal = selected_proposal(context.events[-1], command.proposal_id)
        question: ClarificationQuestion = context.pinned.questions[0]
        receipt: DecisionResult = await store.answer(
            context.pinned.run_id,
            question.id,
            AnswerClarification(
                operation_id=command.operation_id,
                expected_question_revision=question.revision,
                source_versions=source_versions(question.sources),
                kind="answer",
                text=proposal.answer.text,
                basis=proposal.answer.basis,
            ),
        )
        return AppliedAnswer(
            **audit.model_dump(), proposal_id=proposal.proposal_id, receipt=receipt
        )

    def _propose(
        self,
        context: ReviewContext,
        command: PrepareAnswer | RefineAnswer,
        audit: ReviewEvent,
        candidate: AnswerCandidate | None,
    ) -> AnswerProposal | MoreInformation:
        ids: tuple[UUID, ...] = tuple(m.id for m in context.messages)
        previous: UUID | None = next(
            (e.proposal_id for e in reversed(context.events) if isinstance(e, AnswerProposal)), None
        )
        if isinstance(command, RefineAnswer):
            return AnswerProposal(
                **audit.model_dump(),
                proposal_id=uuid4(),
                previous_id=previous,
                message_ids=ids,
                origin="architect",
                model=None,
                answer=command.answer,
            )
        if candidate is None:
            raise Conflict("answer_generation_failed")
        if candidate.question is not None:
            return MoreInformation(
                **audit.model_dump(), question=candidate.question, message_ids=ids
            )
        if candidate.answer is None:
            raise Conflict("answer_generation_failed")
        return AnswerProposal(
            **audit.model_dump(),
            proposal_id=uuid4(),
            previous_id=previous,
            message_ids=ids,
            origin="model",
            model=self.agent.policy.profile.name,
            answer=candidate.answer,
        )
