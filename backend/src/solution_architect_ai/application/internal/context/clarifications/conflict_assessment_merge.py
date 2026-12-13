from typing import Literal
from uuid import UUID

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_question_merge import (
    merge_reasons,
    merge_sources,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)


def record_conflict_assessment(
    by_id: dict[UUID, ConflictAssessment], assessment: ConflictAssessment
) -> None:
    prior: ConflictAssessment | None = by_id.get(assessment.requirement_id)
    if prior is not None and prior.status == "confirmed":
        if assessment.status == "confirmed" and prior.sources != assessment.sources:
            raise StructuredGenerationFailure(
                StructuredErrorCode.SCHEMA_INVALID,
                diagnostic="independent conflicts require distinct source-rule carriers",
            )
        return
    by_id[assessment.requirement_id] = assessment


def summarize_conflict_assessment(
    requirement: RequirementView,
    verdicts: list[ConflictAssessmentVerdict],
    sources: list[SourceRef],
) -> ConflictAssessment:
    statuses: set[str] = {verdict.status for verdict in verdicts}
    status: Literal["candidate", "confirmed", "refuted"] = (
        "confirmed"
        if "confirmed" in statuses and "refuted" not in statuses
        else "refuted"
        if "refuted" in statuses and "confirmed" not in statuses
        else "candidate"
    )
    decisive: list[ConflictAssessmentVerdict] = [
        verdict for verdict in verdicts if verdict.status != "candidate"
    ]
    # A partial window's lack of evidence does not invalidate evidence available
    # elsewhere. Disagreeing decisive verdicts still leave a candidate unresolved.
    reasons: list[ConflictAssessmentVerdict] = (
        [verdict for verdict in decisive if verdict.status == status]
        if status != "candidate"
        else decisive or verdicts
    )
    return ConflictAssessment(
        requirement_id=requirement.id,
        status=status,
        reason=merge_reasons([verdict.reason for verdict in reasons]),
        sources=merge_sources(sources) or requirement.sources,
    )
