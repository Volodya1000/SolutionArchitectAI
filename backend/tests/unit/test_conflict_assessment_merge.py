from uuid import uuid4

import pytest

from solution_architect_ai.application.internal.context.clarifications.conflict_assessment_merge import (
    summarize_conflict_assessment,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.requirements import RequirementCategory


@pytest.mark.parametrize("conclusion", ["confirmed", "refuted"])
def test_inconclusive_window_does_not_override_the_explanation_with_complete_evidence(
    conclusion: str,
) -> None:
    requirement: RequirementView = RequirementView(
        id=uuid4(),
        category=RequirementCategory.CONTRADICTION,
        original_text="Reserve for 12 hours. Reserve for 36 hours.",
        normalized_text="Incompatible reserve limits",
        sources=[],
    )
    evidence: list[Evidence] = [
        Evidence(fragment_id="f0", quote="Reserve for 12 hours."),
        Evidence(fragment_id="f1", quote="Reserve for 36 hours."),
    ]
    verdict: ConflictAssessmentVerdict = ConflictAssessmentVerdict.model_validate(
        {
            "status": conclusion,
            "reason": "Complete source evidence establishes the conclusion.",
            "evidence": [item.model_dump() for item in evidence],
        }
    )

    result: ConflictAssessment = summarize_conflict_assessment(
        requirement,
        [
            ConflictAssessmentVerdict(
                status="candidate", reason="The first window omits the second limit"
            ),
            verdict,
            ConflictAssessmentVerdict(
                status="candidate", reason="The second window omits the first limit"
            ),
        ],
        [],
    )

    assert result.status == conclusion
    assert result.reason == "Complete source evidence establishes the conclusion."
    assert result.requirement_id == requirement.id


def test_disagreeing_decisive_assessments_stay_unresolved_with_both_reasons() -> None:
    requirement: RequirementView = RequirementView(
        id=uuid4(),
        category=RequirementCategory.CONTRADICTION,
        original_text="Conflicting clauses",
        normalized_text="Conflicting clauses",
        sources=[],
    )
    evidence: list[Evidence] = [
        Evidence(fragment_id="f0", quote="First"),
        Evidence(fragment_id="f1", quote="Second"),
    ]
    result: ConflictAssessment = summarize_conflict_assessment(
        requirement,
        [
            ConflictAssessmentVerdict(
                status="confirmed", reason="Both rules apply", evidence=evidence
            ),
            ConflictAssessmentVerdict(
                status="refuted", reason="Exception excludes the second rule", evidence=evidence[:1]
            ),
        ],
        [],
    )
    assert result.status == "candidate"
    assert result.reason == "Both rules apply\nException excludes the second rule"
