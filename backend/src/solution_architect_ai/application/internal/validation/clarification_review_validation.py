from uuid import UUID

from solution_architect_ai.application.internal.context.clarifications.clarification_decision_selector import (
    applicable_review_decisions,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.requirements import EvidenceStatus


def validate_source_review(
    verdict: SourceReviewVerdict, context: ClarificationContext, question: ClarificationQuestion
) -> None:
    available: set[UUID] = {
        decision.decision_id for decision in applicable_review_decisions(context, question)
    }
    if not set(verdict.answer_decision_ids) <= available:
        raise EvidenceValidationFailure("answer_decision_ids", "unavailable or rejected answer")
    validate_mandatory_correction(verdict, context, question)
    item: Evidence
    for item in verdict.evidence:
        source: SourceRef = verify_evidence(resolve_evidence(item, context), context.part)
        if source.status != EvidenceStatus.VERIFIED:
            raise EvidenceValidationFailure(
                "evidence", "quote not present in selected source window", source
            )
    verdict.answer_decision_ids = list(dict.fromkeys(verdict.answer_decision_ids))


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
