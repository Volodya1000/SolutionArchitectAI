from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionReviewVerdict,
    ReviewedQuestionDecision,
)


def retain_necessary_decisions(
    verdicts: list[DecisionReviewVerdict],
) -> list[ClarificationQuestion]:
    if any(item.resolved for item in verdicts):
        return []
    components: list[set[int]] = [
        {item.component_index for item in verdict.decisions} for verdict in verdicts
    ]
    if not components or any(items != components[0] for items in components):
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID, diagnostic="inconsistent decision decomposition"
        )
    groups: dict[int, list[ReviewedQuestionDecision]] = {}
    for verdict in verdicts:
        for item in verdict.decisions:
            groups.setdefault(item.component_index, []).append(item)
    retained: list[ClarificationQuestion] = []
    for index in sorted(groups):
        reviews: list[ReviewedQuestionDecision] = groups[index]
        if not all(item.necessary for item in reviews):
            continue
        question: ClarificationQuestion = reviews[0].question.model_copy(deep=True)
        question.blocking = all(item.design_dependency == "blocking" for item in reviews)
        question.basis += "\n" + reviews[0].reason
        retained.append(question)
    return retained
