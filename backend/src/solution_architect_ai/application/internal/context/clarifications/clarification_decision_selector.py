from uuid import UUID

from solution_architect_ai.application.internal.context.clarifications.clarification_history_matcher import (
    ClarificationHistoryMatcher,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)


def applicable_review_decisions(
    context: ClarificationContext, question: ClarificationQuestion | None = None
) -> list[DecisionResult]:
    matcher: ClarificationHistoryMatcher = ClarificationHistoryMatcher(
        context.all_fragments or context.part.fragments, context.requirements
    )
    revisions: dict[UUID, int] = {
        previous.id: previous.revision
        for previous in context.history
        if previous.status != "open"
        and matcher.rebind(previous) is not None
        and not (
            question is not None
            and question.previous_basis is not None
            and previous.gap_key == question.gap_key
        )
    }
    return [
        decision
        for decision in context.decisions
        if decision.resolution != "rejected"
        and (
            revisions.get(decision.question_id) == decision.question_revision
            or (
                question is not None
                and question.status == "answered"
                and decision.kind == "answer"
                and decision.question_id == question.id
                and decision.question_revision == question.revision
            )
        )
    ]
