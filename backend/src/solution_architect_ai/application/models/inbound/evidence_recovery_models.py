from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


class EvidenceFailureStage(StrEnum):
    QUESTIONS = "clarification_questions"
    CONFLICT_ASSESSMENT = "conflict_assessment"
    SOURCE_REVIEW = "source_review"


class EvidenceFailureReason(StrEnum):
    QUOTE_NOT_IN_CONTEXT = "quote_not_in_context"
    INVALID_REQUIREMENT_REFERENCE = "invalid_requirement_reference"
    INVALID_EVIDENCE = "invalid_evidence"


class EvidenceFailureView(DTO):
    id: UUID
    stage: EvidenceFailureStage = EvidenceFailureStage.QUESTIONS
    reason: EvidenceFailureReason = EvidenceFailureReason.QUOTE_NOT_IN_CONTEXT
    source: SourceRef
    matching_sources: list[SourceRef]
    requests: Annotated[int, Field(ge=0)]


class SourceCorrection(DTO):
    failure_id: UUID
    fragment_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
