from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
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


class StartProposal(DTO):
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


class ProposalCommand(DTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    expected_review_digest: ProposalDigest | None = None
    reason: ProposalText | None = None


class ProposalSource(DTO):
    id: UUID
    quote: str
    locator: str
    view_url: str | None = None


class ProposalRequirement(DTO):
    id: UUID
    revision: int
    code: str | None
    title: str
    text: str
    sources: tuple[ProposalSource, ...]
    blockers: tuple[str, ...] = ()


class ProposalViewChoice(DTO):
    id: UUID
    name: str


class ProposalChoices(DTO):
    base_version: int
    base_digest: str
    base_head: str
    observed_head: str
    requirements: tuple[ProposalRequirement, ...]
    views: tuple[ProposalViewChoice, ...]


class ProposalIndexItem(DTO):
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


class ProposalDelta(DTO):
    path: str
    before: str | None
    after: str | None


class ProposalAnalysisRef(DTO):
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


class ProposalStaleBase(DTO):
    version: int
    digest: str
    observed_head: str | None = None
    diff: tuple[ProposalDelta, ...] = ()
    diagnostic: str | None = None


class ProposalEvidence(DTO):
    claim: str
    ref: str
    kind: str
    entity_id: UUID
    revision: int
    quote: str
    sources: tuple[ProposalSource, ...]
    analysis_ref: ProposalAnalysisRef | None = None
    context_text: str = ""


class ProposalReceipt(DTO):
    proposal_id: UUID
    chat_id: UUID
    parent_proposal_id: UUID | None
    status: ProposalStatus


class ProposalProgress(DTO):
    proposal_id: UUID
    chat_id: UUID
    status: ProposalStatus
    base_version: int
    actions: tuple[ProposalAction, ...]


class ProposalIdentity(DTO):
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


class ProposalBasis(DTO):
    base_version: int
    base_digest: str
    base_head: str
    observed_head: str
    input_digest: str | None = None
    requirement: ProposalRequirement
    view_id: UUID


class ProposalDecisionAudit(DTO):
    reason: str | None
    decision_actor_id: UUID
    decision_actor_name: str
    decided_at: datetime


class ProposalView(DTO):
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
        if self.question is not None and (
            self.rationale is not None
            or self.alternative is not None
            or self.candidate_digest is not None
        ):
            raise ValueError("A clarification cannot also present a candidate")
        if (self.accepted_version is None) != (self.accepted_digest is None):
            raise ValueError("The accepted draft requires both version and digest")
        return self

    def with_status(
        self, status: ProposalStatus, *, diagnostics: tuple[str, ...] | None = None
    ) -> Self:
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
        return self.__class__.model_validate(
            {**self.model_dump(), **audit.model_dump(), "status": status}
        )
