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
    *,
    preserve_table_quotes: bool = False,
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
    return retain_groups(groups, preserve_table_quotes=preserve_table_quotes)


def retain_groups(
    groups: dict[int, list[ReviewedQuestionDecision]], *, preserve_table_quotes: bool
) -> list[ClarificationQuestion]:
    retained: list[ClarificationQuestion] = []
    for index in sorted(groups):
        reviews: list[ReviewedQuestionDecision] = groups[index]
        decision: ReviewedQuestionDecision | None = decisive_review(reviews)
        if decision is None:
            continue
        question: ClarificationQuestion = decision.question.model_copy(deep=True)
        if decision.outcome != DecisionOutcome.UNCERTAIN:
            question.blocking = decision.design_dependency == "blocking"
        # The verdict retains the reviewer's interpretation for audit. It is not
        # an additional requirement when the basis is a verbatim table result.
        if not (preserve_table_quotes and is_table_quote(question)):
            question.basis += "\n" + decision.reason
        retained.append(question)
    return retained


def is_table_quote(question: ClarificationQuestion) -> bool:
    return any(
        source.locator is not None
        and source.locator.kind == "table_cell"
        and source.quote.strip() == question.basis
        for source in question.sources
    )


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
