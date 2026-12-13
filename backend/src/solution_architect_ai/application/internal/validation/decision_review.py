from solution_architect_ai.application.internal.agents.clarification_agent import (
    map_clarification_questions,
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
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    AuthorityDecisionReassessmentSelection,
    AuthorityDecisionReviewSelection,
    DecisionNeedAssessment,
    DecisionReassessmentSelection,
    DecisionReviewSelection,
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
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionNeedProof,
    DecisionReviewVerdict,
    ReviewedQuestionDecision,
)


def bind_decision_review(
    selection: DecisionReviewSelection,
    context: ClarificationContext,
    question: ClarificationQuestion,
) -> DecisionReviewVerdict:
    if len({item.component_index for item in selection.decisions}) != len(selection.decisions):
        raise ValueError("duplicate decision component")
    if not selection.decisions and not selection.resolved:
        raise ValueError("each proposed decision needs an assessment")
    reviews: list[ReviewedQuestionDecision] = []
    bindings: dict[str, ContextFragment] = review_source_bindings(context)
    for assessment in selection.decisions:
        candidate: QuestionCandidate = bind_question_selection(
            assessment.decision, context, bindings=bindings
        )
        candidate.gap_key = f"{question.gap_key}:decision:{assessment.component_index}"
        mapped: ClarificationQuestion = map_clarification_questions(
            ClarificationSet(questions=[candidate]),
            context,
        )[0]
        mapped.blocking = assessment.design_dependency == "blocking"
        reviews.append(
            ReviewedQuestionDecision(
                component_index=assessment.component_index,
                question=mapped,
                in_scope=assessment.in_scope,
                premise_supported=assessment.premise_supported,
                answer_present=assessment.answer_present,
                design_dependency=assessment.design_dependency,
                reason=humanize_source_labels(assessment.reason, context),
                sources=[
                    verify_evidence(item, context.part)
                    for item in bind_source_selection(
                        assessment.evidence_fragment_ids,
                        context.part,
                        bindings=bindings,
                    )
                ],
            )
        )
    if isinstance(selection, AuthorityDecisionReviewSelection):
        bind_need_proofs(
            reviews,
            selection.needs,
            strict=coherent_review(context),
            diagnostic=decision_diagnostics(context),
        )
    if (
        coherent_review(context)
        and selection.resolved
        and reviews
        and any(not item.answer_present for item in reviews)
    ):
        raise ValueError("resolved requires an explicit answer to every component")
    verdict: DecisionReviewVerdict = DecisionReviewVerdict(
        resolved=selection.resolved,
        reason=humanize_source_labels(selection.reason, context),
        evidence=bind_source_selection(
            selection.evidence_fragment_ids, context.part, bindings=bindings
        ),
        answer_decision_ids=selection.answer_decision_ids,
        decisions=reviews,
    )
    validate_source_review(verdict, context, question)
    return verdict


def bind_decision_reassessment(
    selection: DecisionReassessmentSelection,
    context: ClarificationContext,
    question: ClarificationQuestion,
) -> DecisionReviewVerdict:
    expected: dict[int, ReviewedQuestionDecision] = {
        item.component_index: item for item in context.review_components
    }
    received: list[int] = [item.component_index for item in selection.assessments]
    if (not selection.resolved or coherent_review(context)) and (
        set(received) != set(expected) or len(received) != len(expected)
    ):
        raise ValueError("assess every frozen decision component exactly once")
    if selection.resolved and received and not coherent_review(context):
        raise ValueError("resolved reassessment must not replace frozen components")
    if selection.resolved and any(not item.answer_present for item in selection.assessments):
        raise ValueError("resolved requires an explicit answer to every frozen component")
    bindings: dict[str, ContextFragment] = review_source_bindings(context)
    verdict: DecisionReviewVerdict = DecisionReviewVerdict(
        resolved=selection.resolved,
        reason=humanize_source_labels(selection.reason, context),
        evidence=bind_source_selection(
            selection.evidence_fragment_ids, context.part, bindings=bindings
        ),
        answer_decision_ids=selection.answer_decision_ids,
        decisions=[
            ReviewedQuestionDecision(
                component_index=item.component_index,
                question=expected[item.component_index].question,
                in_scope=item.in_scope,
                premise_supported=item.premise_supported,
                answer_present=item.answer_present,
                design_dependency=item.design_dependency,
                reason=humanize_source_labels(item.reason, context),
                sources=[
                    verify_evidence(source, context.part)
                    for source in bind_source_selection(
                        item.evidence_fragment_ids, context.part, bindings=bindings
                    )
                ],
            )
            for item in selection.assessments
        ],
    )
    if isinstance(selection, AuthorityDecisionReassessmentSelection):
        bind_need_proofs(
            verdict.decisions,
            selection.needs,
            strict=coherent_review(context),
            diagnostic=decision_diagnostics(context),
        )
    validate_source_review(verdict, context, question)
    return verdict


def bind_need_proofs(
    reviews: list[ReviewedQuestionDecision],
    needs: list[DecisionNeedAssessment],
    *,
    strict: bool = True,
    diagnostic: bool = True,
) -> None:
    by_index: dict[int, DecisionNeedAssessment] = {item.component_index: item for item in needs}
    if len(by_index) != len(needs) or set(by_index) != {item.component_index for item in reviews}:
        raise ValueError("each decision requires its own authority and necessity proof")
    for review in reviews:
        need: DecisionNeedAssessment = by_index[review.component_index]
        if strict:
            validate_need_authority(review, need, diagnostic=diagnostic)
        review.need = DecisionNeedProof(
            authority=need.authority,
            requires_stakeholder_choice=need.requires_stakeholder_choice,
            minimum_compliant_behavior=need.minimum_compliant_behavior,
            reason=need.reason,
        )


def validate_need_authority(
    review: ReviewedQuestionDecision, need: DecisionNeedProof, *, diagnostic: bool
) -> None:
    unanswered_dependency: bool = (
        review.in_scope
        and review.premise_supported
        and not review.answer_present
        and review.design_dependency != "none"
    )
    if unanswered_dependency and need.authority in {"architect", "implementation"}:
        reason: str = "inconsistent design dependency and authority: architect choices have dependency none; external state/commit policies require their actual authority"
        raise DecisionReviewValidationFailure(reason) if diagnostic else ValueError(reason)


def coherent_review(context: ClarificationContext) -> bool:
    return (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_review_prompt_version
        in {"clarify-review-15", "clarify-review-16", "clarify-review-17"}
    )


def decision_diagnostics(context: ClarificationContext) -> bool:
    return (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_review_prompt_version
        in {"clarify-review-16", "clarify-review-17"}
    )
