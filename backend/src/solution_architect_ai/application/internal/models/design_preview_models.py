from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureModel


@dataclass(frozen=True)
class DesignDelta:
    """Full JSON records, including nested before/after values; these are not Git SHAs."""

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
    status: Literal["ready", "invalid", "conflict", "already_accounted", "needs_input"]
    candidate: ArchitectureModel | None = None
    candidate_digest: str | None = None
    review_digest: str | None = None
    diff: tuple[DesignDelta, ...] = ()
    expected_old: tuple[DesignPrecondition, ...] = ()
    bindings: tuple[DesignBinding, ...] = ()
    diagnostics: tuple[ValidationIssue, ...] = ()
    affected_ids: tuple[UUID, ...] = ()
    affected_view_ids: tuple[UUID, ...] = ()
