from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.outbound.evidence_models import Evidence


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
