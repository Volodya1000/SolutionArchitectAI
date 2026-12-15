from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.values import PositiveRevision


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
    parent_question_id: UUID | None = None

    def validate_local(self) -> None:
        PositiveRevision(self.revision)
        if self.status not in {"open", "answered", "assumed"}:
            raise ValueError("Unknown analysis question status")


@dataclass(frozen=True)
class AnalysisAssumption:
    responsible: str
    verification_condition: str
    consequences: str
    mitigation: str


@dataclass(frozen=True)
class AnswerContent:
    text: str
    basis: str

    def __post_init__(self) -> None:
        if not self.text.strip() or not self.basis.strip():
            raise ValueError("An answer requires text and basis")


@dataclass(frozen=True)
class AssumptionContent:
    answer: AnswerContent
    details: AnalysisAssumption
    risk_id: UUID

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.details.responsible,
                self.details.verification_condition,
                self.details.consequences,
                self.details.mitigation,
            )
        ):
            raise ValueError("An assumption requires complete verification and risk details")


@dataclass(frozen=True)
class ResolutionAudit:
    reason: str
    actor_id: UUID
    author: str
    at: datetime

    def __post_init__(self) -> None:
        if not self.reason.strip() or not self.author.strip():
            raise ValueError("Resolution requires a reason and author")


@dataclass(frozen=True)
class ResolvedAssumption:
    status: str
    audit: ResolutionAudit

    def __post_init__(self) -> None:
        if self.status not in {"confirmed", "rejected"}:
            raise ValueError("Unknown assumption resolution")


@dataclass(frozen=True)
class LegacyResolution:
    """Historical confirmations predate resolution authorship; never fabricate an audit."""

    status: str

    def __post_init__(self) -> None:
        if self.status not in {"confirmed", "rejected"}:
            raise ValueError("Unknown historical assumption resolution")


@dataclass(frozen=True)
class AnalysisRevision:
    revision: int
    text: str
    basis: str
    assumption: AnalysisAssumption
    scope: str | None
    author_id: UUID
    author: str
    created_at: datetime
    reason: str | None = None
    residual_question_id: UUID | None = None


@dataclass(frozen=True)
class RevisionAudit:
    actor_id: UUID
    author: str
    at: datetime
    reason: str
    previous_revisions: tuple[AnalysisRevision, ...]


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
    scope: str | None = None
    residual_question_id: UUID | None = None
    revision_audit: RevisionAudit | None = None

    @property
    def content(self) -> AnswerContent | AssumptionContent:
        answer: AnswerContent = AnswerContent(self.text, self.basis)
        if self.kind == "answer" and self.assumption is None and self.risk_id is None:
            return answer
        if self.kind == "assumption" and self.assumption is not None and self.risk_id is not None:
            return AssumptionContent(answer, self.assumption, self.risk_id)
        raise ValueError("Answer/assumption content and risk must agree")

    @property
    def resolution_state(self) -> ResolvedAssumption | LegacyResolution | None:
        values: tuple[str | UUID | datetime | None, ...] = (
            self.resolution_reason,
            self.resolved_by,
            self.resolved_author,
            self.resolved_at,
        )
        if self.resolution == "pending":
            if any(value is not None for value in values):
                raise ValueError("Pending answers cannot contain a resolution audit")
            return None
        if self.kind == "assumption" and all(value is None for value in values):
            return LegacyResolution(self.resolution)
        if (
            self.kind != "assumption"
            or self.resolution_reason is None
            or self.resolved_by is None
            or self.resolved_author is None
            or self.resolved_at is None
        ):
            raise ValueError("A resolved assumption requires a complete audit")
        return ResolvedAssumption(
            self.resolution,
            ResolutionAudit(
                self.resolution_reason, self.resolved_by, self.resolved_author, self.resolved_at
            ),
        )

    def validate_local(self) -> None:
        PositiveRevision(self.question_revision)
        PositiveRevision(self.revision)
        _content: AnswerContent | AssumptionContent = self.content
        _resolution: ResolvedAssumption | LegacyResolution | None = self.resolution_state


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
