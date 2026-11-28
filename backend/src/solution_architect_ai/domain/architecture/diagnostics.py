from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    entity_id: UUID | None
    field: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    issues: tuple[ValidationIssue, ...] = ()
    scope: str = "structure"

    @property
    def valid(self) -> bool:
        return not self.issues
