import re
from typing import LiteralString

from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


class EvidenceValidationFailure(ValueError):
    def __init__(
        self,
        field_path: str,
        reason: str,
        source: SourceRef | None = None,
        *,
        feedback: str | None = None,
        rule: LiteralString | None = None,
    ) -> None:
        super().__init__(reason)
        self.field_path: str = field_path
        self.reason: str = reason
        self.feedback: str = feedback or reason
        self.rule: str | None = rule
        self.source: SourceRef | None = source


class MissingDecisionReferences(EvidenceValidationFailure):
    def __init__(self, missing: set[str]) -> None:
        # The server assigns aliases. No model keys, answer text or document IDs in logs.
        aliases: str = ", ".join(
            sorted(key for key in missing if re.fullmatch(r"A[1-9][0-9]*", key))
        )
        super().__init__(
            "refs",
            "Добавьте ссылки на решения в refs зависимых объектов: " + aliases,
            feedback=f"Missing IDs: {aliases}. Add each to refs of its affected participant, dataset or route alongside R IDs. Text alone does not count.",
        )
        self.rule = "missing_decision " + aliases[:100]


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
