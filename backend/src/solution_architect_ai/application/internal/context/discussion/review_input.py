from typing import Literal
from uuid import UUID

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerProposal,
    AssumptionProposal,
    AssumptionPurpose,
    ReviewProposal,
    VerificationProposal,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
    RiskView,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.domain.messages import MessageRole


class ReviewMessage(DTO):
    id: UUID
    role: MessageRole
    content: str


class ReviewInput(DTO):
    target_question: ClarificationQuestion
    considered_assumption: DecisionResult | None
    related_questions: list[ClarificationQuestion]
    related_decisions: list[DecisionResult]
    risks: list[RiskView]
    requirements: list[RequirementView]
    source_fragments: list[SourceRef]
    conversation: list[ReviewMessage]
    latest_proposal: ReviewProposal | None
    purpose: AssumptionPurpose | Literal["answer"]


def review_input(
    context: ReviewContext, purpose: AssumptionPurpose | Literal["answer"]
) -> ReviewInput:
    question: ClarificationQuestion = context.pinned.questions[0]
    decision: DecisionResult | None = next(
        (
            d
            for d in context.pinned.decisions
            if d.question_id == question.id and d.question_revision == question.revision
        ),
        None,
    )
    # Keep the pinned state intact; deduplicate only the model input projection.
    return ReviewInput(
        target_question=question.model_copy(update={"sources": []}),
        considered_assumption=decision,
        related_questions=[q for q in context.pinned.questions if q.id != question.id],
        related_decisions=[d for d in context.pinned.decisions if d != decision],
        risks=context.pinned.risks,
        requirements=context.pinned.requirements,
        source_fragments=context.sources,
        conversation=[
            ReviewMessage(id=m.id, role=m.role, content=m.content) for m in context.messages
        ],
        latest_proposal=context.events[-1]
        if context.events
        and isinstance(
            context.events[-1], (AnswerProposal, AssumptionProposal, VerificationProposal)
        )
        else None,
        purpose=purpose,
    )
