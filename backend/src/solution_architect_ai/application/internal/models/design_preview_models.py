from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validated_model import ValidatedArchitectureModel
from solution_architect_ai.domain.immutability import require_immutable


class DesignPreviewStatus(StrEnum):
    READY = "ready"
    INVALID = "invalid"
    CONFLICT = "conflict"
    ALREADY_ACCOUNTED = "already_accounted"
    NEEDS_INPUT = "needs_input"


@dataclass(frozen=True)
class DesignDelta:
    """Full canonical JSON records, including nested before and after values."""

    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class DesignPrecondition:
    path: str
    expected_old: str | None
    digest: str | None


@dataclass(frozen=True)
class DesignBinding:
    local_key: str
    id: UUID


@dataclass(frozen=True)
class DesignPreview:
    status: DesignPreviewStatus
    candidate: ArchitectureModel | None = None
    candidate_digest: str | None = None
    review_digest: str | None = None
    diff: tuple[DesignDelta, ...] = ()
    expected_old: tuple[DesignPrecondition, ...] = ()
    bindings: tuple[DesignBinding, ...] = ()
    diagnostics: tuple[ValidationIssue, ...] = ()
    affected_ids: tuple[UUID, ...] = ()
    affected_view_ids: tuple[UUID, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", DesignPreviewStatus(self.status))
        require_immutable(self)
        if (self.candidate is None) != (self.candidate_digest is None):
            raise ValueError("Candidate and digest must be present together")
        if self.status == DesignPreviewStatus.READY and (
            self.candidate is None or self.review_digest is None or not self.diff
        ):
            raise ValueError("READY requires a candidate, review digest and changes")
        if self.status == DesignPreviewStatus.READY and self.candidate is not None:
            ValidatedArchitectureModel(self.candidate)
        if (
            self.status in {DesignPreviewStatus.NEEDS_INPUT, DesignPreviewStatus.CONFLICT}
            and self.candidate is not None
        ):
            raise ValueError("An unresolved preview cannot contain a candidate")
