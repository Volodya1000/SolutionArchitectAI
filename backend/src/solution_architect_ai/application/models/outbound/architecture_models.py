from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validated_model import ValidatedArchitectureModel


@dataclass(frozen=True)
class DecodedModel:
    model: ArchitectureModel | None
    validation: ValidationResult

    @property
    def validated(self) -> ValidatedArchitectureModel | None:
        if self.model is None or not self.validation.valid:
            return None
        return ValidatedArchitectureModel(self.model)


@dataclass(frozen=True)
class DraftRevision:
    task_id: UUID
    version: int
    last_valid_version: int | None
    raw_json: str
    canonical_json: str | None
    validation: ValidationResult
    author_id: UUID
    author_name: str
    created_at: datetime
    base_head: str | None = None
