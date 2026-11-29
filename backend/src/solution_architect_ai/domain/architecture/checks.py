from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from solution_architect_ai.domain.architecture.common import (
    Approval,
    EntityRevision,
    Quality,
    SubjectRef,
)


class CheckOutcome(StrEnum):
    PASSED = "passed"
    VIOLATION = "violation"
    NOT_APPLICABLE = "not_applicable"
    NOT_RUN = "not_run"


class Freshness(StrEnum):
    CURRENT = "current"
    STALE = "stale"


class CheckOrigin(StrEnum):
    RUNTIME = "runtime"
    DOCUMENTARY_MANUAL = "documentary_manual"
    ANALYSIS = "analysis"


@dataclass(frozen=True)
# Frozen domain/wire record preserves the approved flat contract.
class CheckResult:  # pylint: disable=too-many-instance-attributes
    """Source checks bind their source IDs and evaluated scope through a versioned input digest."""

    id: UUID
    subject: str
    basis: str
    result: CheckOutcome = CheckOutcome.NOT_RUN
    details: str = ""
    quality: Quality = field(default_factory=Quality)
    method: str = "not_run"
    subject_refs: tuple[SubjectRef, ...] = ()
    source_ids: tuple[UUID, ...] = ()
    rule_refs: tuple[EntityRevision, ...] = ()
    input_digest: str | None = None
    validator_id: str | None = None
    validator_version: str | None = None
    evaluated_scope: tuple[UUID, ...] = ()
    freshness: Freshness = Freshness.STALE
    origin: CheckOrigin = CheckOrigin.RUNTIME
    layout_dependent: bool = False


@dataclass(frozen=True)
class CheckReport:
    method: str = "not_run"
    approval: Approval = field(default_factory=Approval)
    check_ids: tuple[UUID, ...] = ()
