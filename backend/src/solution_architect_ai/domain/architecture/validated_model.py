from dataclasses import dataclass

from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.immutability import require_immutable


@dataclass(frozen=True)
class ValidatedArchitectureModel:
    """A checked immutable graph; ArchitectureModel remains an editable candidate."""

    model: ArchitectureModel

    def __post_init__(self) -> None:
        require_immutable(self.model)
        result: ValidationResult = validate_model(self.model)
        if not result.valid:
            raise ValueError("Architecture snapshot violates model invariants")
