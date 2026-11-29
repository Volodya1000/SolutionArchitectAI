from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


@dataclass(frozen=True)
class EntityRevision:
    id: UUID
    revision: int


class SubjectKind(StrEnum):
    OBJECT = "object"
    RELATIONSHIP = "relationship"
    REQUIREMENT = "requirement"
    RULE = "rule"
    DECISION = "decision"
    SOURCE = "source"
    CHECK = "check"
    VIEW = "view"
    FOLDER = "folder"
    SCOPE = "scope"


@dataclass(frozen=True)
class SubjectRef:
    kind: SubjectKind
    id: UUID
    revision: int = 1


class QualityStatus(StrEnum):
    CONFIRMED = "confirmed"
    NEEDS_REVIEW = "needs_review"
    VIOLATION = "violation"
    INSUFFICIENT_DATA = "insufficient_data"


class ApprovalStatus(StrEnum):
    NOT_REQUESTED = "not_requested"
    PENDING = "pending"
    STALE = "stale"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Provenance:
    kind: str
    author: str
    source_ids: tuple[UUID, ...] = ()
    basis: tuple[str, ...] = ()
    fragment: str | None = None
    subject_refs: tuple[SubjectRef, ...] = ()
    requirement_refs: tuple[EntityRevision, ...] = ()
    rule_refs: tuple[EntityRevision, ...] = ()
    decision_refs: tuple[EntityRevision, ...] = ()


@dataclass(frozen=True)
class Quality:
    status: QualityStatus = QualityStatus.NEEDS_REVIEW
    basis: str = "Architecture checks have not run"
    check_ids: tuple[UUID, ...] = ()
    input_digest: str | None = None


@dataclass(frozen=True)
class Approval:
    status: ApprovalStatus = ApprovalStatus.NOT_REQUESTED
    note: str = "Human approval has not been requested"
    input_digest: str | None = None
