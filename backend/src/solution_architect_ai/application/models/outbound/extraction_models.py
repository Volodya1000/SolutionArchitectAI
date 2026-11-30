from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    StoredExtractionSummary,
)


class StoredExtractionMatches(DTO):
    active: StoredExtractionSummary | None
    current_completed: StoredExtractionSummary | None
    latest_completed: StoredExtractionSummary | None


class PartResult(DTO):
    part_id: str
    requirements: list[RequirementView]
    fragment_ids: list[str]
