from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalDigest,
    ProposalSource,
)
from solution_architect_ai.domain.architecture.common import SubjectKind

type ApplicabilityKind = Literal[SubjectKind.REQUIREMENT, SubjectKind.RULE]


class Applicability(StrEnum):
    APPLICABLE = "applicable"
    NOT_APPLICABLE = "not_applicable"
    UNRESOLVED = "unresolved"


class ApplicabilityChoice(DTO):
    kind: ApplicabilityKind
    id: UUID
    revision: Annotated[int, Field(ge=1)]
    applicability: Applicability
    reason: Annotated[str, Field(max_length=2000)] = ""
    semantic_reviewed: Annotated[bool, Field(strict=True)] = False

    @model_validator(mode="after")
    def explicit_decision(self) -> Self:
        if self.applicability != Applicability.UNRESOLVED and not self.reason.strip():
            raise ValueError("reason is required for a resolved scope decision")
        if self.applicability != Applicability.APPLICABLE and self.semantic_reviewed:
            raise ValueError("Semantic review applies only to applicable obligations")
        return self


class ConfirmApplicability(DTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    expected_review_digest: Annotated[
        ProposalDigest,
        Field(
            description="Opaque saved-review revision from ApplicabilityView.review_digest, not the proposal acceptance digest. "
            "Every newly persisted review changes it, including equal decisions and needs_input without a candidate."
        ),
    ]
    snapshot_digest: ProposalDigest
    choices: Annotated[tuple[ApplicabilityChoice, ...], Field(max_length=512)]
    confirm_catalogue: Literal[True]

    @field_validator("confirm_catalogue", mode="before")
    @classmethod
    def explicit_confirmation(cls, value: object) -> object:
        if value is not True:
            raise ValueError("Explicit catalogue confirmation is required")
        return value


class ApplicabilityRow(DTO):
    kind: ApplicabilityKind
    id: UUID
    revision: int
    title: str
    text: str
    sources: tuple[ProposalSource, ...]
    support_problem: str | None
    choice: ApplicabilityChoice


class ApplicabilityView(DTO):
    proposal_id: UUID
    snapshot_digest: str
    review_digest: Annotated[
        str,
        Field(
            description="Opaque revision of this complete review baseline. Bind choices and confirmation to this token; "
            "refetching a different token requires a fresh review. Not the ProposalView acceptance digest."
        ),
    ]
    base_version: int
    requirement: str
    target: str
    rationale: str
    rows: tuple[ApplicabilityRow, ...]
    can_review: bool
    actor_name: str | None = None
    decided_at: datetime | None = None
