from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.requirements import SourcePin


@dataclass(frozen=True)
class AnalysisSourceVersion:
    version_id: UUID
    sha256: str


@dataclass(frozen=True)
class AnalysisEvidence:
    file_id: UUID | None
    version_id: UUID | None
    sha256: str | None
    fragment_id: str
    quote: str
    status: str
    reason: str | None
    locator_kind: str | None = None
    locator_start: int | None = None
    locator_end: int | None = None
    locator_section: str | None = None
    locator_path: str = ""


@dataclass(frozen=True)
# Frozen domain/wire record preserves the approved flat contract.
class AnalysisQuestion:  # pylint: disable=too-many-instance-attributes
    id: UUID
    gap_key: str
    revision: int
    text: str
    basis: str
    dependent_decision: str
    blocking: bool
    requirement_ids: tuple[UUID, ...]
    sources: tuple[AnalysisEvidence, ...]
    status: str = "open"
    previous_basis: str | None = None
    previous_sources: tuple[AnalysisEvidence, ...] = ()
    mandatory_conflict: str | None = None
    mandatory_conflict_resolved: bool = False
    source_fingerprints: tuple[tuple[str, str], ...] = ()
    requirement_fingerprints: tuple[tuple[UUID, str], ...] = ()
    requirement_basis_fingerprints: tuple[tuple[UUID, str], ...] = ()


@dataclass(frozen=True)
class AnalysisAssumption:
    responsible: str
    verification_condition: str
    consequences: str
    mitigation: str


@dataclass(frozen=True)
# Frozen domain/wire record preserves the approved flat contract.
class AnalysisAnswer:  # pylint: disable=too-many-instance-attributes
    operation_id: UUID
    run_id: UUID
    question_id: UUID
    question_revision: int
    decision_id: UUID
    kind: str
    text: str
    basis: str
    author_id: UUID
    author: str
    created_at: datetime
    requirement_ids: tuple[UUID, ...]
    source_versions: tuple[AnalysisSourceVersion, ...] = ()
    assumption: AnalysisAssumption | None = None
    risk_id: UUID | None = None
    resolution: str = "pending"
    resolution_reason: str | None = None
    revision: int = 1
    resolved_by: UUID | None = None
    resolved_author: str | None = None
    resolved_at: datetime | None = None


@dataclass(frozen=True)
class AnalysisRisk:
    id: UUID
    decision_id: UUID
    consequences: str
    mitigation: str
    status: str = "open"
    resolution_reason: str | None = None


@dataclass(frozen=True)
# Frozen domain/wire record preserves the approved flat contract.
class AnalysisSnapshot:  # pylint: disable=too-many-instance-attributes
    run_id: UUID
    cycle: int
    resume_version: int
    digest: str
    requirement_refs: tuple[EntityRevision, ...]
    questions: tuple[AnalysisQuestion, ...] = ()
    answers: tuple[AnalysisAnswer, ...] = ()
    risks: tuple[AnalysisRisk, ...] = ()
    source_check_ids: tuple[UUID, ...] = ()
    sources: tuple[SourcePin, ...] = ()
    history_id: UUID | None = None
    completed_at: datetime | None = None
    question_history: tuple[AnalysisQuestion, ...] = ()
