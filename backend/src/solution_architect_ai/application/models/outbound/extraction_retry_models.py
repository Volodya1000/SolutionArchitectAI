from dataclasses import dataclass

from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView


@dataclass(frozen=True)
class ExtractionRetrySnapshot:
    view: ExtractionView
    attempts_used: int
    execution_active: bool = False
    context_digest: str | None = None
