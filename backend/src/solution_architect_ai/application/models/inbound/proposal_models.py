from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.domain.architecture.analysis import AnalysisSourceVersion

type ProposalText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]
type ProposalDigest = Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]


class StartProposal(DTO):
    operation_id: UUID
    request_text: ProposalText
    expected_version: Annotated[int, Field(ge=1)]
    expected_digest: ProposalDigest
    requirement_id: UUID
    requirement_revision: Annotated[int, Field(ge=1)]
    view_id: UUID
    confirm_evidence: Literal[True]
    parent_proposal_id: UUID | None = None
    feedback: ProposalText | None = None

    @field_validator("confirm_evidence", mode="before")
    @classmethod
    def explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit evidence confirmation must be true")
        return value

    @model_validator(mode="after")
    def revision_feedback(self) -> Self:
        if (self.parent_proposal_id is None) != (self.feedback is None):
            raise ValueError("A revision requires both parent_proposal_id and feedback")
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


class ProposalView(DTO):
    proposal_id: UUID
    message_id: UUID
    task_id: UUID
    chat_id: UUID
    parent_proposal_id: UUID | None
    request_text: str
    status: str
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
    actions: tuple[str, ...] = ()
    evidence: tuple[ProposalEvidence, ...] = ()
    coverage: tuple[str, ...] = ()
    model_profile: str = ""
    unknown_conditions: tuple[str, ...] = ()
    gap: str | None = None
    dependent_decision: str | None = None
    decision_actor_id: UUID | None = None
    decision_actor_name: str | None = None
    decided_at: datetime | None = None
