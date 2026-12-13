from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionOutcome,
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
    return retain_groups(groups)


def retain_groups(groups: dict[int, list[ReviewedQuestionDecision]]) -> list[ClarificationQuestion]:
    retained: list[ClarificationQuestion] = []
    for index in sorted(groups):
        reviews: list[ReviewedQuestionDecision] = groups[index]
        decision: ReviewedQuestionDecision | None = decisive_review(reviews)
        if decision is None:
            continue
        question: ClarificationQuestion = decision.question.model_copy(deep=True)
        if decision.outcome != DecisionOutcome.UNCERTAIN:
            question.blocking = decision.design_dependency == "blocking"
        question.basis += "\n" + decision.reason
        retained.append(question)
    return retained


def decisive_review(reviews: list[ReviewedQuestionDecision]) -> ReviewedQuestionDecision | None:
    # A grounded answer settles the choice. An incompatible judgement about the
    # same evidence is not a new fact, particularly in historical flag-based reviews.
    if any(item.answer_present for item in reviews):
        return None
    positive: list[ReviewedQuestionDecision] = [item for item in reviews if item.necessary]
    if not positive:
        if all(item.outcome == DecisionOutcome.UNCERTAIN for item in reviews):
            return reviews[0]
        return None
    for item in reviews:
        if item.outcome in {DecisionOutcome.REFUTED, DecisionOutcome.OUT_OF_SCOPE} and any(
            all(source not in other.sources for other in positive) for source in item.sources
        ):
            return None
    return next((item for item in positive if item.design_dependency == "nonblocking"), positive[0])
