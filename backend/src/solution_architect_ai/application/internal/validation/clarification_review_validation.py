from uuid import UUID

from solution_architect_ai.application.internal.context.clarifications.clarification_decision_selector import (
    applicable_review_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    subject_requirement_ids,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.evidence import (
    reverify_source,
    verify_evidence,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionReviewVerdict,
    QuestionReviewSelection,
    QuestionReviewVerdict,
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.requirements import EvidenceStatus


def map_review_selection(
    selection: QuestionReviewSelection, context: ClarificationContext
) -> QuestionReviewVerdict:
    fragments: dict[str, ContextFragment] = review_source_bindings(context)
    evidence: list[Evidence] = []
    identifier: str
    for identifier in dict.fromkeys(selection.evidence_fragment_ids):
        fragment: ContextFragment | None = fragments.get(identifier)
        if fragment is None:
            source: SourceRef = SourceRef(
                file_id=None,
                version_id=None,
                sha256=None,
                fragment_id=identifier,
                locator=None,
                quote="",
                status=EvidenceStatus.UNVERIFIED,
                reason="fragment_not_in_context",
            )
            raise EvidenceValidationFailure(
                "evidence_fragment_ids", "unavailable review fragment", source
            )
        evidence.append(Evidence(fragment_id=str(fragment.fragment_id), quote=fragment.text))
    return QuestionReviewVerdict(
        resolved=selection.resolved,
        reason=selection.reason,
        relevance=selection.relevance,
        blocking_justified=selection.blocking_justified,
        evidence=evidence,
        answer_decision_ids=selection.answer_decision_ids,
    )


def validate_source_review(
    verdict: SourceReviewVerdict, context: ClarificationContext, question: ClarificationQuestion
) -> None:
    available: set[UUID] = {
        decision.decision_id for decision in applicable_review_decisions(context, question)
    }
    if not set(verdict.answer_decision_ids) <= available:
        raise EvidenceValidationFailure("answer_decision_ids", "unavailable or rejected answer")
    validate_mandatory_correction(verdict, context, question)
    if isinstance(verdict, DecisionReviewVerdict):
        validate_decision_sources(verdict, context)
    item: Evidence
    for item in verdict.evidence:
        source: SourceRef = verify_evidence(resolve_evidence(item, context), context.part)
        if source.status != EvidenceStatus.VERIFIED:
            raise EvidenceValidationFailure(
                "evidence", "quote not present in selected source window", source
            )
    verdict.answer_decision_ids = list(dict.fromkeys(verdict.answer_decision_ids))


def validate_decision_sources(
    verdict: DecisionReviewVerdict, context: ClarificationContext
) -> None:
    if (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_review_prompt_version
        in {
            "clarify-review-13",
            "clarify-review-14",
            "clarify-review-15",
            "clarify-review-16",
            "clarify-review-17",
        }
        and any(item.need is None for item in verdict.decisions)
    ):
        raise EvidenceValidationFailure("decisions", "decision authority proof missing")
    validate_frozen_components(verdict, context)
    for review in verdict.decisions:
        if set(subject_requirement_ids(review.question.sources, context)) != {
            str(identifier) for identifier in review.question.requirement_ids
        }:
            raise EvidenceValidationFailure(
                "requirement_ids", "decision targets do not own its subject"
            )
        for source in [*review.question.sources, *review.sources]:
            validate_decision_source(source, context)


def validate_frozen_components(
    verdict: DecisionReviewVerdict, context: ClarificationContext
) -> None:
    if context.review_components and (
        not verdict.resolved
        or (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version
            in {"clarify-review-15", "clarify-review-16", "clarify-review-17", "clarify-review-18"}
        )
    ):
        expected: dict[int, ClarificationQuestion] = {
            item.component_index: item.question for item in context.review_components
        }
        if len(verdict.decisions) != len(expected) or any(
            expected.get(item.component_index) != item.question for item in verdict.decisions
        ):
            raise EvidenceValidationFailure("decisions", "frozen decision decomposition changed")


def validate_decision_source(source: SourceRef, context: ClarificationContext) -> None:
    if source.status != EvidenceStatus.VERIFIED or source != reverify_source(source, context.part):
        raise EvidenceValidationFailure(
            "decisions", "decision source identity or text changed", source
        )


def validate_mandatory_correction(
    verdict: SourceReviewVerdict, context: ClarificationContext, question: ClarificationQuestion
) -> None:
    if question.mandatory_conflict is None or not verdict.resolved:
        return
    corrections: set[UUID] = {
        decision.decision_id
        for decision in applicable_review_decisions(context, question)
        if decision.question_id == question.id
        and decision.question_revision == question.revision
        and decision.kind == "answer"
    }
    if not verdict.answer_decision_ids or not set(verdict.answer_decision_ids) <= corrections:
        raise EvidenceValidationFailure(
            "answer_decision_ids", "current factual correction required"
        )
