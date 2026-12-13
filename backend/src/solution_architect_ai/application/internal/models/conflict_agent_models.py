from typing import Literal, Self

from pydantic import Field, model_validator

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ContextSource,
    DecisionHistoryContext,
)
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.outbound.evidence_models import Content


class ConflictAssessmentPayload(DTO):
    role: Literal["conflict_assessment"] = "conflict_assessment"
    decisions: list[DecisionHistoryContext] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
    candidate_description: str
    fragments: list[ContextSource]
    candidate_fragment_ids: list[str] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )


class ConflictAssessmentSelection(DTO):
    status: Literal["candidate", "confirmed", "refuted"]
    reason: Text
    evidence_fragment_ids: list[Content] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_selected_evidence(self) -> Self:
        if self.status == "confirmed" and len(set(self.evidence_fragment_ids)) < 2:
            raise ValueError("Confirmed conflict requires two distinct source ranges")
        if self.status == "refuted" and not self.evidence_fragment_ids:
            raise ValueError("Refuted conflict requires a resolving source range")
        return self
