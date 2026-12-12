from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


class EvidenceValidationFailure(ValueError):
    def __init__(self, field_path: str, reason: str, source: SourceRef | None = None) -> None:
        super().__init__(reason)
        self.field_path: str = field_path
        self.reason: str = reason
        self.source: SourceRef | None = source
