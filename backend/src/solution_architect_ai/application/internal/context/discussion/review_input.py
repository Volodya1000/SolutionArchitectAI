from typing import Literal

from solution_architect_ai.application.internal.models.answer_review_context_models import (
    ReviewInput,
    ReviewMessage,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AppliedAnswer,
    AssumptionPurpose,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext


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
        latest_review=context.events[-1]
        if context.events and not isinstance(context.events[-1], AppliedAnswer)
        else None,
        purpose=purpose,
    )
