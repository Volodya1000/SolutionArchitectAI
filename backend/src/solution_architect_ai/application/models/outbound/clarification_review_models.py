from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.evidence_models import Content, Evidence

type QuestionRelevance = Literal[
    "business_decision",
    "external_contract",
    "contradiction",
    "implementation_detail",
    "out_of_scope",
    "false_premise",
    "already_answered",
]


class SourceReviewVerdict(DTO):
    resolved: bool
    reason: Text
    evidence: list[Evidence] = Field(default_factory=list, max_length=20)
    answer_decision_ids: list[UUID] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_evidence(self) -> Self:
        if self.resolved and not (self.evidence or self.answer_decision_ids):
            raise ValueError("A resolving condition requires source evidence or a recorded answer")
        return self


class QuestionReviewVerdict(SourceReviewVerdict):
    relevance: QuestionRelevance = Field(
        description="Classify the missing decision before deciding whether the question is needed.",
    )
    blocking_justified: bool = Field(
        description="True only if initial architectural design cannot proceed, not merely implementation.",
    )

    @model_validator(mode="after")
    def require_review_grounds(self) -> Self:
        if (
            self.relevance
            in {"implementation_detail", "out_of_scope", "false_premise", "already_answered"}
            or self.blocking_justified is False
        ) and not (self.evidence or self.answer_decision_ids):
            raise ValueError("Omitting or unblocking a question requires verified grounds")
        return self

    @property
    def unnecessary(self) -> bool:
        return self.relevance in {
            "implementation_detail",
            "out_of_scope",
            "false_premise",
            "already_answered",
        }


class QuestionReviewSelection(DTO):
    resolved: bool
    reason: Text
    relevance: QuestionRelevance = Field(
        description=(
            "out_of_scope when the question proposes a capability not requested or needed for an "
            "existing required outcome, even if a business owner could choose to add it."
        )
    )
    blocking_justified: bool
    evidence_fragment_ids: list[Content] = Field(
        max_length=20,
        description="Select exact supplied fragment_id values; the server binds their authentic text.",
    )
    answer_decision_ids: list[UUID] = Field(default_factory=list, max_length=20)


class DecisionNeedProof(DTO):
    authority: Literal["stakeholder", "external_contract", "architect", "implementation"]
    requires_stakeholder_choice: bool
    minimum_compliant_behavior: Text
    reason: Text

    @model_validator(mode="after")
    def require_consistent_authority(self) -> Self:
        if self.authority in {"architect", "implementation"} and self.requires_stakeholder_choice:
            raise ValueError("an architect-owned choice cannot require stakeholder input")
        return self


class DecisionOutcome(StrEnum):
    REQUIRED = "required"
    LATER = "later"
    CONFLICT = "conflict"
    ANSWERED = "answered"
    ARCHITECT = "architect"
    OUT_OF_SCOPE = "out_of_scope"
    REFUTED = "refuted"
    UNCERTAIN = "uncertain"


class ReviewedQuestionDecision(DTO):
    outcome: DecisionOutcome | None = Field(default=None, exclude_if=lambda value: value is None)
    component_index: int
    question: ClarificationQuestion
    in_scope: bool
    premise_supported: bool
    answer_present: bool
    design_dependency: Literal["blocking", "nonblocking", "none"]
    reason: Text
    sources: list[SourceRef]
    need: DecisionNeedProof | None = Field(default=None, exclude_if=lambda value: value is None)

    @property
    def necessary(self) -> bool:
        return (
            self.in_scope
            and self.premise_supported
            and not self.answer_present
            and self.design_dependency != "none"
            and (
                self.need is None
                or (
                    self.need.authority in {"stakeholder", "external_contract"}
                    and self.need.requires_stakeholder_choice
                )
            )
        )


class DecisionReviewVerdict(SourceReviewVerdict):
    decisions: list[ReviewedQuestionDecision]
