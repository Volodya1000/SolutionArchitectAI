from typing import Literal, Self

from pydantic import Field, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.outbound.evidence_models import Evidence


class ConflictAssessmentVerdict(DTO):
    status: Literal["candidate", "confirmed", "refuted"]
    reason: Text
    evidence: list[Evidence] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_authentic_evidence(self) -> Self:
        if self.status == "confirmed" and len({item.quote for item in self.evidence}) < 2:
            raise ValueError("Confirmed conflict requires two distinct source statements")
        if self.status == "refuted" and not self.evidence:
            raise ValueError("Refuted conflict requires a resolving source statement")
        return self
