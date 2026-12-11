"""Pinned A-07 operations; human coverage never grants architectural approval."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.diagram_models import DiagramSource
from solution_architect_ai.application.models.inbound.proposal_models import ProposalSource
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import RelationshipKind
from solution_architect_ai.domain.architecture.requirements import SourcePin

type CheckText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]
type CheckDigest = Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]
type ClockTime = Annotated[str, StringConstraints(pattern="^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
type CheckOutcome = Literal["passed", "violation", "not_applicable", "not_checked"]
type CheckFreshness = Literal["current", "stale"]


class CheckTarget(DTO):
    kind: Literal["object", "relationship"]
    id: UUID


class CoverageSubject(CheckTarget):
    revision: Annotated[int, Field(ge=1)]


class ForbiddenRelationship(DTO):
    kind: Literal["forbidden_relationship"]
    source_id: UUID
    target_id: UUID
    relationship_kind: RelationshipKind


class RequiredReachability(DTO):
    kind: Literal["required_reachability"]
    source_id: UUID
    target_id: UUID
    data_id: UUID


class AttributeEquals(DTO):
    kind: Literal["attribute_equals"]
    subject: CheckTarget
    attribute: Literal["protocol", "port", "security", "access_mode", "mode", "classification"]
    value: str | Annotated[int, Field(strict=True)] | Annotated[bool, Field(strict=True)]


class TimeNotAfter(DTO):
    kind: Literal["time_not_after"]
    subject: CheckTarget
    attribute: Literal["readiness", "transfer_window"]
    latest: ClockTime
    time_basis: CheckText
    day_offset: Annotated[int, Field(ge=0, le=7, strict=True)]


type DeclaredCheck = Annotated[
    ForbiddenRelationship | RequiredReachability | AttributeEquals | TimeNotAfter,
    Field(discriminator="kind"),
]


class StartFormalChecks(DTO):
    operation_id: UUID
    source: DiagramSource


class CheckJournalSelection(DTO):
    source: DiagramSource
    run_id: UUID | None = None


class FormalCheckReceipt(DTO):
    operation_id: UUID
    run_id: UUID
    source: DiagramSource
    model_digest: CheckDigest
    created_at: datetime


class CheckSubject(CoverageSubject):
    name: str
    model_href: str | None


class CheckFixContext(DTO):
    eligible: bool
    blocked_reason: str | None
    source: DiagramSource
    requirement: EntityRevision | None
    view_id: UUID | None
    design_scope: Literal["component_responsibility", "data_flows", "interactions"] | None
    subject_id: UUID | None


class FormalCheckRow(DTO):
    id: UUID
    run_id: UUID
    category: Literal["structure", "topology", "declared_rule", "requirement", "source"]
    title: str
    outcome: CheckOutcome
    basis: str
    details: str
    subjects: tuple[CheckSubject, ...]
    requirement: EntityRevision | None
    rule: EntityRevision | None
    sources: tuple[ProposalSource, ...]
    source_pins: tuple[SourcePin, ...]
    checker_id: str
    checker_version: str
    evaluated_source: DiagramSource
    input_digest: CheckDigest
    freshness: CheckFreshness
    blocking: bool
    declaration: DeclaredCheck | None
    fix_context: CheckFixContext


class FormalCheckRun(DTO):
    id: UUID
    task_id: UUID
    source: DiagramSource
    model_digest: CheckDigest
    trigger: Literal["explicit", "publication"]
    status: Literal["queued", "completed", "failed"]
    checker_version: str
    actor_id: UUID
    actor_name: str
    created_at: datetime
    completed_at: datetime | None
    results: tuple[FormalCheckRow, ...]
    error_code: str | None


class ConfirmManualCoverage(DTO):
    operation_id: UUID
    source: DiagramSource
    requirement: EntityRevision
    subjects: Annotated[tuple[CoverageSubject, ...], Field(min_length=1, max_length=100)]
    basis: CheckText
    source_ids: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=100)]
    confirm_coverage: Literal[True]
    assumption_decision_id: UUID | None = None

    @field_validator("confirm_coverage", mode="before")
    @classmethod
    def explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit human coverage confirmation must be true")
        return value


class ManualCoverageView(DTO):
    id: UUID
    operation_id: UUID
    task_id: UUID
    requirement: EntityRevision
    subjects: tuple[CheckSubject, ...]
    basis: str
    sources: tuple[ProposalSource, ...]
    source_pins: tuple[SourcePin, ...]
    actor_id: UUID
    actor_name: str
    created_at: datetime
    evaluated_source: DiagramSource
    input_digest: CheckDigest
    freshness: CheckFreshness
    assumption_decision_id: UUID | None
    status: Literal["human_confirmed"] = "human_confirmed"


class CheckRequirement(DTO):
    id: UUID
    revision: int
    code: str | None
    text: str
    sources: tuple[ProposalSource, ...]
    coverage_status: Literal["needs_manual", "human_confirmed", "stale"]


class CheckSummary(DTO):
    passed: int
    violations: int
    not_applicable: int
    not_checked: int
    stale: int
    needs_manual: int
    blocking: int


class CheckRisk(DTO):
    id: UUID
    decision_id: UUID
    analysis_run_id: UUID
    cycle: int
    analysis_digest: CheckDigest
    status: str
    consequences: str
    mitigation: str
    resolution_reason: str | None


class CheckEvidenceSource(DTO):
    source: ProposalSource
    pin: SourcePin


class RiskVerificationPin(DTO):
    id: UUID
    decision_id: UUID
    analysis_run_id: UUID
    cycle: Annotated[int, Field(ge=0)]
    analysis_digest: CheckDigest


class RiskEvidenceSelection(DTO):
    subjects: Annotated[tuple[CoverageSubject, ...], Field(min_length=1, max_length=100)]
    basis: CheckText
    source_pins: Annotated[tuple[SourcePin, ...], Field(min_length=1, max_length=100)]


class ConfirmRiskVerification(DTO):
    operation_id: UUID
    source: DiagramSource
    risk: RiskVerificationPin
    evidence: RiskEvidenceSelection
    confirm_verification: Literal[True]

    @field_validator("confirm_verification", mode="before")
    @classmethod
    def explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit human risk verification must be true")
        return value


class HumanVerificationEvidence(DTO):
    subjects: tuple[CheckSubject, ...]
    basis: str
    sources: tuple[ProposalSource, ...]
    source_pins: tuple[SourcePin, ...]
    actor_id: UUID
    actor_name: str
    created_at: datetime
    evaluated_source: DiagramSource
    input_digest: CheckDigest
    freshness: CheckFreshness


class RiskVerificationView(DTO):
    id: UUID
    operation_id: UUID
    task_id: UUID
    risk: RiskVerificationPin
    evidence: HumanVerificationEvidence
    status: Literal["human_verified"] = "human_verified"


class CheckJournal(DTO):
    task_id: UUID
    source: DiagramSource
    model_digest: CheckDigest
    revision_label: str
    is_current_snapshot: bool
    latest_run: FormalCheckRun | None
    selected_run: FormalCheckRun | None
    results: tuple[FormalCheckRow, ...]
    manual_coverage: tuple[ManualCoverageView, ...]
    risk_verifications: tuple[RiskVerificationView, ...]
    requirements: tuple[CheckRequirement, ...]
    risks: tuple[CheckRisk, ...]
    available_evidence_sources: tuple[CheckEvidenceSource, ...]
    available_subjects: tuple[CheckSubject, ...]
    summary: CheckSummary
    run_required: bool = False
    semantic_review: Literal["not_checked"] = "not_checked"


class CheckDiscussionContext(DTO):
    run_id: UUID
    source: DiagramSource
    model_digest: CheckDigest
    check: FormalCheckRow
