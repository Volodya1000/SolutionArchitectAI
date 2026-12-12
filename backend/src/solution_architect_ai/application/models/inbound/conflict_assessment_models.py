from typing import Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


class ConflictAssessment(DTO):
    requirement_id: UUID
    status: Literal["candidate", "confirmed", "refuted"]
    reason: Text
    sources: list[SourceRef] = Field(default_factory=list)
