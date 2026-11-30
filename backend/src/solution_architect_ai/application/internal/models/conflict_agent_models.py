from typing import Literal

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ContextSource,
)
from solution_architect_ai.application.models.inbound.chat_dto import DTO


class ConflictAssessmentPayload(DTO):
    role: Literal["conflict_assessment"] = "conflict_assessment"
    candidate_description: str
    fragments: list[ContextSource]
