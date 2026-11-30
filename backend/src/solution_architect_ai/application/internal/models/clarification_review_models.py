from dataclasses import dataclass, field

from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationReviewCoverage,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)


@dataclass(frozen=True)
class ClarificationReviewResult:
    questions: list[ClarificationQuestion]
    coverage: ClarificationReviewCoverage
    assessments: list[ConflictAssessment] = field(default_factory=list)
