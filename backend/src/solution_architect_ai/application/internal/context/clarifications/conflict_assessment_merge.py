from typing import Literal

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
