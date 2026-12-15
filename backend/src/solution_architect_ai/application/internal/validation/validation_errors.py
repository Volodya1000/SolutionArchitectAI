from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


class EvidenceValidationFailure(ValueError):
    def __init__(
        self,
        field_path: str,
        reason: str,
        source: SourceRef | None = None,
        *,
        feedback: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.field_path: str = field_path
        self.reason: str = reason
        self.feedback: str = feedback or reason
        self.source: SourceRef | None = source


class SourceInventoryValidationFailure(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.diagnostic: str = "non_requirement_fragments: " + reason


class DecisionReviewValidationFailure(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.diagnostic: str = "decisions: " + reason


class ConflictAssessmentValidationFailure(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.diagnostic: str = "candidate: " + reason
