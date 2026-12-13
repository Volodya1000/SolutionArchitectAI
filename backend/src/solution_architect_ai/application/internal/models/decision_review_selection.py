from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from solution_architect_ai.application.internal.models.clarification_agent_models import (
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.source_selection import SourceIdentifiers
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionNeedProof,
    DecisionOutcome,
)


class DecisionEvidenceAssessment(DTO):
    component_index: Annotated[int, Field(ge=0, le=20)]
    in_scope: bool
    premise_supported: bool
    answer_present: bool
    design_dependency: Literal["blocking", "nonblocking", "none"]
    reason: Text
    evidence_fragment_ids: SourceIdentifiers


class DecisionAssessmentSelection(DTO):
    component_index: Annotated[int, Field(ge=0, le=20)]
    decision: QuestionSelection
    in_scope: bool
    premise_supported: bool
    answer_present: bool
    design_dependency: Literal["blocking", "nonblocking", "none"]
    reason: Text
    evidence_fragment_ids: SourceIdentifiers


class DecisionReassessmentSelection(DTO):
    resolved: bool
    reason: Text
    evidence_fragment_ids: list[str] = Field(max_length=20)
    answer_decision_ids: list[UUID] = Field(max_length=20)
    assessments: Annotated[list[DecisionEvidenceAssessment], Field(max_length=20)]


class DecisionReviewSelection(DTO):
    resolved: bool
    reason: Text
    evidence_fragment_ids: list[str] = Field(max_length=20)
    answer_decision_ids: list[UUID] = Field(max_length=20)
    decisions: Annotated[list[DecisionAssessmentSelection], Field(max_length=20)]


class DecisionNeedAssessment(DecisionNeedProof):
    component_index: Annotated[int, Field(ge=0, le=20)]


class AuthorityDecisionReviewSelection(DecisionReviewSelection):
    needs: Annotated[list[DecisionNeedAssessment], Field(max_length=20)]


class AuthorityDecisionReassessmentSelection(DecisionReassessmentSelection):
    needs: Annotated[list[DecisionNeedAssessment], Field(max_length=20)]


class DecisionCheck(DTO):
    outcome: DecisionOutcome
    reason: Text
    evidence_fragment_ids: list[str] = Field(max_length=20)
    answer_decision_ids: list[UUID] = Field(default_factory=list, max_length=20)
    component_text: Text | None = None
    component_fragment_ids: SourceIdentifiers | None = None

    @model_validator(mode="after")
    def require_grounds(self) -> Self:
        if self.answer_decision_ids and self.outcome != DecisionOutcome.ANSWERED:
            raise ValueError("Only an answer may resolve a choice with decision IDs")
        if self.outcome != DecisionOutcome.UNCERTAIN and not (
            self.evidence_fragment_ids or self.answer_decision_ids
        ):
            raise ValueError("A decisive assessment requires specific grounds")
        return self


class DecisionChecks(DTO):
    checks: Annotated[list[DecisionCheck], Field(min_length=1, max_length=20)]
