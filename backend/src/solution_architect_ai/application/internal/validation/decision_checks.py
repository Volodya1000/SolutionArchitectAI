from typing import Literal
from uuid import UUID

from solution_architect_ai.application.internal.agents.clarification_agent import (
    map_clarification_questions,
)
from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    same_source_clause,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    bind_question_selection,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    humanize_source_labels,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
    QuestionCandidate,
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    DecisionCheck,
    DecisionChecks,
)
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    validate_source_review,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    DecisionReviewValidationFailure,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionOutcome,
    DecisionReviewVerdict,
    ReviewedQuestionDecision,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence


def covers_subject(sources: list[SourceRef], subject: list[SourceRef]) -> bool:
    return all(any(same_source_clause(pin, other) for other in sources) for pin in subject)


def component_subject(
    selection: DecisionChecks,
    index: int,
    context: ClarificationContext,
    question: ClarificationQuestion,
) -> ClarificationQuestion:
    check: DecisionCheck = selection.checks[index]
    if context.review_components or len(selection.checks) == 1:
        subject: ClarificationQuestion = (
            context.review_components[index].question if context.review_components else question
        )
        if check.component_text and check.component_text != subject.text:
            raise DecisionReviewValidationFailure("do not replace an existing question")
        return subject
    return split_subject(check, index, context, question)


def split_subject(
    check: DecisionCheck, index: int, context: ClarificationContext, question: ClarificationQuestion
) -> ClarificationQuestion:
    if not check.component_text or not check.component_fragment_ids or question.mandatory_conflict:
        raise DecisionReviewValidationFailure("a split requires each choice and its own subject")
    candidate: QuestionCandidate = bind_question_selection(
        QuestionSelection(
            gap_key=f"{question.gap_key}:decision:{index}",
            text=check.component_text,
            basis=check.reason,
            dependent_decision=question.dependent_decision,
            blocking=question.blocking,
            subject_fragment_ids=check.component_fragment_ids,
        ),
        context,
    )
    component: ClarificationQuestion = map_clarification_questions(
        ClarificationSet(questions=[candidate]), context
    )[0]
    if not covers_subject(question.sources, component.sources):
        raise DecisionReviewValidationFailure("component outside original question")
    return component


def subject_answers(context: ClarificationContext, subject: ClarificationQuestion) -> set[UUID]:
    questions: set[tuple[UUID, int]] = {
        (prior.id, prior.revision)
        for prior in context.history
        if any(same_source_clause(a, b) for a in prior.sources for b in subject.sources)
    }
    return {
        item.decision_id
        for item in context.decisions
        if item.kind == "answer" and (item.question_id, item.question_revision) in questions
    }


def check_grounds(
    check: DecisionCheck,
    subject: ClarificationQuestion,
    sources: list[SourceRef],
    context: ClarificationContext,
) -> None:
    if not set(check.answer_decision_ids) <= subject_answers(context, subject):
        raise DecisionReviewValidationFailure("answer does not govern this subject")
    if check.answer_decision_ids or check.outcome == DecisionOutcome.UNCERTAIN:
        return
    if not any(same_source_clause(a, b) for a in sources for b in subject.sources):
        raise DecisionReviewValidationFailure(
            "cite the governed subject alongside decisive evidence"
        )
    if check.outcome == DecisionOutcome.CONFLICT and (
        len(subject.sources) < 2 or not covers_subject(sources, subject.sources)
    ):
        raise DecisionReviewValidationFailure("conflict requires both original alternatives")


def dependency(outcome: DecisionOutcome) -> Literal["blocking", "nonblocking", "none"]:
    if outcome in {DecisionOutcome.REQUIRED, DecisionOutcome.CONFLICT}:
        return "blocking"
    return "nonblocking" if outcome == DecisionOutcome.LATER else "none"


def bind_checks(
    selection: DecisionChecks, context: ClarificationContext, question: ClarificationQuestion
) -> DecisionReviewVerdict:
    if context.review_components and len(selection.checks) != len(context.review_components):
        raise DecisionReviewValidationFailure("review every frozen choice exactly once")
    bindings: dict[str, ContextFragment] = review_source_bindings(context)
    reviews: list[ReviewedQuestionDecision] = []
    evidence: list[Evidence] = []
    for index, check in enumerate(selection.checks):
        subject: ClarificationQuestion = component_subject(selection, index, context, question)
        selected: list[Evidence] = bind_source_selection(
            check.evidence_fragment_ids, context.part, bindings=bindings
        )
        sources: list[SourceRef] = [verify_evidence(item, context.part) for item in selected]
        check_grounds(check, subject, sources, context)
        evidence.extend(selected)
        outcome: DecisionOutcome = check.outcome
        reviews.append(
            ReviewedQuestionDecision(
                component_index=index,
                question=subject,
                outcome=outcome,
                reason=humanize_source_labels(check.reason, context),
                sources=sources,
                in_scope=outcome != DecisionOutcome.OUT_OF_SCOPE,
                premise_supported=outcome != DecisionOutcome.REFUTED,
                answer_present=outcome == DecisionOutcome.ANSWERED,
                design_dependency=dependency(outcome),
            )
        )
    verdict: DecisionReviewVerdict = DecisionReviewVerdict(
        resolved=all(item.answer_present for item in reviews),
        reason="\n".join(item.reason for item in reviews),
        evidence=evidence,
        answer_decision_ids=[
            identifier for check in selection.checks for identifier in check.answer_decision_ids
        ],
        decisions=reviews,
    )
    validate_source_review(verdict, context, question)
    return verdict
