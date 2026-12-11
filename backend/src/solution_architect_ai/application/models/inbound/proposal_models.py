from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.task_models import GitSha
from solution_architect_ai.domain.architecture.analysis import AnalysisSourceVersion

type ProposalText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]
type ProposalDigest = Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]


class ProposalStatus(StrEnum):
    RUNNING = "running"
    READY = "ready"
    NEEDS_INPUT = "needs_input"
    INVALID = "invalid"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    STALE = "stale"
    ALREADY_ACCOUNTED = "already_accounted"
    ACCEPTED = "accepted"


class ProposalAction(StrEnum):
    CANCEL = "cancel"
    REJECT = "reject"
    REVISE = "revise"
    ACCEPT = "accept"


class StartProposal(ImmutableDTO):
    operation_id: UUID
    design_scope: Literal["component_responsibility", "data_flows", "interactions"] = (
        "component_responsibility"
    )
    data_subject_id: UUID | None = None
    interaction_subject_id: UUID | None = None
    request_text: ProposalText
    expected_version: Annotated[int, Field(ge=1)]
    expected_digest: ProposalDigest
    requirement_id: UUID
    requirement_revision: Annotated[int, Field(ge=1)]
    view_id: UUID
    confirm_evidence: Literal[True]
    parent_proposal_id: UUID | None = None
    feedback: ProposalText | None = None
    expected_base_head: GitSha | None = None
    expected_observed_head: GitSha | None = None
    source_sketch_id: UUID | None = None

    @field_validator("confirm_evidence", mode="before")
    @classmethod
    def explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit evidence confirmation must be true")
        return value

    @model_validator(mode="after")
    def revision_feedback(self) -> Self:
        if self.data_subject_id is not None and self.design_scope != "data_flows":
            raise ValueError("A data subject requires data_flows scope")
        if self.interaction_subject_id is not None and self.design_scope != "interactions":
            raise ValueError("An interaction subject requires interactions scope")
        if (self.parent_proposal_id is None) != (self.feedback is None):
            raise ValueError("A revision requires both parent_proposal_id and feedback")
        if (self.expected_base_head is None) != (self.expected_observed_head is None):
            raise ValueError("A confirmed Git base requires both HEADs")
        return self


class ProposalCommand(ImmutableDTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    expected_review_digest: ProposalDigest | None = None
    reason: ProposalText | None = None


class ProposalSource(ImmutableDTO):
    id: UUID
    quote: str
    locator: str
    view_url: str | None = None


class ProposalRequirement(ImmutableDTO):
    id: UUID
    revision: int
    code: str | None
    title: str
    text: str
    sources: tuple[ProposalSource, ...]
    blockers: tuple[str, ...] = ()


class ProposalViewChoice(ImmutableDTO):
    id: UUID
    name: str


class ProposalChoices(ImmutableDTO):
    base_version: int
    base_digest: str
    base_head: str
    observed_head: str
    requirements: tuple[ProposalRequirement, ...]
    views: tuple[ProposalViewChoice, ...]


class ProposalIndexItem(ImmutableDTO):
    proposal_id: UUID
    task_id: UUID
    chat_id: UUID
    parent_proposal_id: UUID | None
    request_text: str
    status: ProposalStatus
    base_version: int
    base_digest: str
    requirement: ProposalRequirement
    created_at: datetime


class ProposalDelta(ImmutableDTO):
    path: str
    before: str | None
    after: str | None


class ProposalAnalysisRef(ImmutableDTO):
    kind: Literal["question", "answer", "risk"]
    id: UUID
    revision: int
    run_id: UUID
    cycle: int
    question_id: UUID | None = None
    question_revision: int | None = None
    decision_id: UUID | None = None
    source_versions: tuple[AnalysisSourceVersion, ...] = ()
    answer_kind: str | None = None
    status: str | None = None
    author: str | None = None
    created_at: datetime | None = None
    unverified_assumption: bool = False


class ProposalStaleBase(ImmutableDTO):
    version: int
    digest: str
    observed_head: str | None = None
    diff: tuple[ProposalDelta, ...] = ()
    diagnostic: str | None = None


class ProposalEvidence(ImmutableDTO):
    claim: str
    ref: str
    kind: str
    entity_id: UUID
    revision: int
    quote: str
    sources: tuple[ProposalSource, ...]
    analysis_ref: ProposalAnalysisRef | None = None
    context_text: str = ""


class ProposalReceipt(ImmutableDTO):
    proposal_id: UUID
    chat_id: UUID
    parent_proposal_id: UUID | None
    status: ProposalStatus


class ProposalProgress(ImmutableDTO):
    proposal_id: UUID
    chat_id: UUID
    status: ProposalStatus
    base_version: int
    actions: tuple[ProposalAction, ...]


class ProposalIdentity(ImmutableDTO):
    data_subject_id: UUID | None = None
    interaction_subject_id: UUID | None = None
    design_scope: Literal["component_responsibility", "data_flows", "interactions"] = (
        "component_responsibility"
    )
    proposal_id: UUID
    message_id: UUID
    task_id: UUID
    chat_id: UUID
    parent_proposal_id: UUID | None
    request_text: str
    author_name: str
    created_at: datetime
    feedback: str | None = None
    source_sketch_id: UUID | None = None


class ProposalBasis(ImmutableDTO):
    base_version: int
    base_digest: str
    base_head: str
    observed_head: str
    input_digest: str | None = None
    requirement: ProposalRequirement
    view_id: UUID


class ProposalDecisionAudit(ImmutableDTO):
    reason: str | None
    decision_actor_id: UUID
    decision_actor_name: str
    decided_at: datetime


class ProposalAcceptanceReceipt(ImmutableDTO):
    version: int
    digest: str

    @model_validator(mode="after")
    def validate_receipt(self) -> Self:
        if (
            self.version < 1
            or len(self.digest) != 64
            or any(c not in "0123456789abcdef" for c in self.digest)
        ):
            raise ValueError("Acceptance requires a positive version and SHA-256 digest")
        return self


class ProposalView(ImmutableDTO):
    data_subject_id: UUID | None = None
    interaction_subject_id: UUID | None = None
    design_scope: Literal["component_responsibility", "data_flows", "interactions"] = (
        "component_responsibility"
    )
    proposal_id: UUID
    message_id: UUID
    task_id: UUID
    chat_id: UUID
    parent_proposal_id: UUID | None
    request_text: str
    status: ProposalStatus
    base_version: int
    base_digest: str
    base_head: str
    observed_head: str
    input_digest: str | None = None
    candidate_digest: str | None = None
    review_digest: str | None = None
    requirement: ProposalRequirement
    view_id: UUID
    rationale: str | None = None
    alternative: str | None = None
    question: str | None = None
    diff: tuple[ProposalDelta, ...] = ()
    diagnostics: tuple[str, ...] = ()
    affected_ids: tuple[UUID, ...] = ()
    affected_views: tuple[UUID, ...] = ()
    author_name: str
    created_at: datetime
    reason: str | None = None
    feedback: str | None = None
    accepted_version: int | None = None
    accepted_digest: str | None = None
    stale_base: ProposalStaleBase | None = None
    actions: tuple[ProposalAction, ...] = ()
    evidence: tuple[ProposalEvidence, ...] = ()
    coverage: tuple[str, ...] = ()
    model_profile: str = ""
    unknown_conditions: tuple[str, ...] = ()
    gap: str | None = None
    dependent_decision: str | None = None
    decision_actor_id: UUID | None = None
    decision_actor_name: str | None = None
    decided_at: datetime | None = None
    applicability_review_available: bool = False
    source_sketch_id: UUID | None = None

    @classmethod
    def started(
        cls,
        identity: ProposalIdentity,
        basis: ProposalBasis,
        coverage: tuple[str, ...],
        profile: str,
    ) -> Self:
        return cls.model_validate(
            {
                **identity.model_dump(),
                **basis.model_dump(),
                "status": ProposalStatus.RUNNING,
                "coverage": coverage,
                "diagnostics": coverage,
                "model_profile": profile,
            }
        )

    @model_validator(mode="after")
    def validate_content(self) -> Self:
        candidate_fields: tuple[str | None, ...] = (
            self.rationale,
            self.alternative,
            self.candidate_digest,
        )
        if self.question is not None and any(value is not None for value in candidate_fields):
            raise ValueError("A clarification cannot also present a candidate")
        self._validate_decision()
        self._validate_generation()
        return self

    def _validate_generation(self) -> None:
        candidate_fields: tuple[str | None, ...] = (
            self.candidate_digest,
            self.review_digest,
            self.rationale,
            self.alternative,
        )
        missing_result: bool = any(value is None for value in candidate_fields)
        has_result: bool = any(value is not None for value in (*candidate_fields, self.question))
        missing_question: bool = any(
            value is None for value in (self.question, self.gap, self.dependent_decision)
        )
        if self.status in {ProposalStatus.READY, ProposalStatus.ACCEPTED} and (
            missing_result or not self.diff
        ):
            raise ValueError("READY requires a candidate, review digest and changes")
        if self.status == ProposalStatus.RUNNING and has_result:
            raise ValueError("A running proposal cannot contain a generation result")
        if self.status == ProposalStatus.NEEDS_INPUT and missing_question:
            raise ValueError("NEEDS_INPUT requires a question, gap and dependent decision")

    def model_copy(self, *, update: Mapping[str, object] | None = None, deep: bool = False) -> Self:
        result: Self = super().model_copy(update=update, deep=deep)
        if result.status != self.status and self.status in {
            ProposalStatus.ACCEPTED,
            ProposalStatus.REJECTED,
            ProposalStatus.ALREADY_ACCOUNTED,
            ProposalStatus.SUPERSEDED,
        }:
            raise ValueError("A decided proposal cannot change state")
        return result

    @property
    def decision_audit(self) -> ProposalDecisionAudit | None:
        audit_values: tuple[UUID | str | datetime | None, ...] = (
            self.decision_actor_id,
            self.decision_actor_name,
            self.decided_at,
        )
        if all(value is None for value in audit_values):
            if self.reason is not None:
                raise ValueError("Decision reason requires an audit")
            return None
        if (
            self.decision_actor_id is None
            or self.decision_actor_name is None
            or self.decided_at is None
        ):
            raise ValueError("Decision audit must be complete")
        return ProposalDecisionAudit(
            reason=self.reason,
            decision_actor_id=self.decision_actor_id,
            decision_actor_name=self.decision_actor_name,
            decided_at=self.decided_at,
        )

    @property
    def acceptance_receipt(self) -> ProposalAcceptanceReceipt | None:
        if self.accepted_version is None and self.accepted_digest is None:
            return None
        if self.accepted_version is None or self.accepted_digest is None:
            raise ValueError("The accepted draft requires both version and digest")
        return ProposalAcceptanceReceipt(version=self.accepted_version, digest=self.accepted_digest)

    def _validate_decision(self) -> None:
        audit: ProposalDecisionAudit | None = self.decision_audit
        receipt: ProposalAcceptanceReceipt | None = self.acceptance_receipt
        if self.status in {ProposalStatus.ACCEPTED, ProposalStatus.REJECTED} and audit is None:
            raise ValueError("A human decision requires an audit")
        if self.status == ProposalStatus.ACCEPTED:
            self._validate_acceptance(receipt)
        elif receipt is not None:
            raise ValueError("Only ACCEPTED can contain an acceptance receipt")

    def _validate_acceptance(self, receipt: ProposalAcceptanceReceipt | None) -> None:
        if receipt is None:
            raise ValueError("ACCEPTED requires an acceptance receipt")
        if receipt.digest != self.candidate_digest:
            raise ValueError("Acceptance must identify the reviewed candidate")
        if receipt.version != self.base_version + 1:
            raise ValueError("Acceptance receipt must extend the reviewed base")

    def accept(self, receipt: ProposalAcceptanceReceipt, audit: ProposalDecisionAudit) -> Self:
        if self.status != ProposalStatus.READY:
            raise ValueError("Only READY can be accepted")
        return self.model_copy(
            update={
                **audit.model_dump(),
                "status": ProposalStatus.ACCEPTED,
                "accepted_version": receipt.version,
                "accepted_digest": receipt.digest,
            }
        )

    def mark_stale(self, base: ProposalStaleBase | None, diagnostics: tuple[str, ...]) -> Self:
        if self.status != ProposalStatus.READY:
            raise ValueError("Only READY can become stale")
        return self.model_copy(
            update={"status": ProposalStatus.STALE, "stale_base": base, "diagnostics": diagnostics}
        )

    def with_status(
        self, status: ProposalStatus, *, diagnostics: tuple[str, ...] | None = None
    ) -> Self:
        allowed: dict[ProposalStatus, frozenset[ProposalStatus]] = {
            ProposalStatus.RUNNING: frozenset(
                {
                    ProposalStatus.CANCELLED,
                    ProposalStatus.FAILED,
                    ProposalStatus.INTERRUPTED,
                    ProposalStatus.SUPERSEDED,
                }
            ),
            ProposalStatus.READY: frozenset({ProposalStatus.STALE, ProposalStatus.SUPERSEDED}),
            ProposalStatus.NEEDS_INPUT: frozenset({ProposalStatus.SUPERSEDED}),
            ProposalStatus.INVALID: frozenset({ProposalStatus.SUPERSEDED}),
            ProposalStatus.STALE: frozenset({ProposalStatus.SUPERSEDED}),
            ProposalStatus.FAILED: frozenset({ProposalStatus.SUPERSEDED}),
            ProposalStatus.INTERRUPTED: frozenset({ProposalStatus.SUPERSEDED}),
            ProposalStatus.CANCELLED: frozenset({ProposalStatus.SUPERSEDED}),
        }
        if status != self.status and status not in allowed.get(self.status, frozenset()):
            raise ValueError("Invalid proposal status transition")
        return self.__class__.model_validate(
            {
                **self.model_dump(),
                "status": status,
                "diagnostics": self.diagnostics if diagnostics is None else diagnostics,
            }
        )

    def with_actions(self, actions: tuple[ProposalAction, ...]) -> Self:
        return self.__class__.model_validate(
            {
                **self.model_dump(),
                "actions": actions,
                "applicability_review_available": self.applicability_review_available
                and self.status in {ProposalStatus.READY, ProposalStatus.NEEDS_INPUT},
            }
        )

    def with_decision(self, status: ProposalStatus, audit: ProposalDecisionAudit) -> Self:
        if not (
            (status == ProposalStatus.REJECTED and self.status == ProposalStatus.READY)
            or (status == ProposalStatus.CANCELLED and self.status == ProposalStatus.RUNNING)
        ):
            raise ValueError("Invalid proposal decision transition")
        return self.__class__.model_validate(
            {**self.model_dump(), **audit.model_dump(), "status": status}
        )
