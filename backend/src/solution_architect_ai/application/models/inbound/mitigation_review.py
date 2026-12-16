from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.clarification_models import (
    DecisionResult,
    RiskView,
)
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO


class MitigationContent(ImmutableDTO):
    mitigation: Text
    rationale: Text
    scope: Text


class MitigationTarget(ImmutableDTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=0, strict=True)]
    decision_id: UUID
    expected_decision_revision: Annotated[int, Field(ge=1, strict=True)]
    expected_risk_revision: Annotated[int, Field(ge=1, strict=True)]


class ProposeMitigation(MitigationTarget):
    action: Literal["propose"]
    content: MitigationContent


class RefineMitigation(MitigationTarget):
    action: Literal["refine"]
    proposal_id: UUID
    content: MitigationContent


class RejectMitigation(MitigationTarget):
    action: Literal["reject"]
    proposal_id: UUID
    reason: Text


class ConfirmMitigation(MitigationTarget):
    action: Literal["confirm"]
    proposal_id: UUID


type MitigationCommand = Annotated[
    ProposeMitigation | RefineMitigation | RejectMitigation | ConfirmMitigation,
    Field(discriminator="action"),
]


class MitigationBasis(ImmutableDTO):
    risk: RiskView
    decision: DecisionResult


class MitigationProposal(ImmutableDTO):
    proposal_id: UUID
    before: MitigationBasis
    content: MitigationContent


class MitigationEvent(ImmutableDTO):
    operation_id: UUID
    version: int
    author_id: UUID
    author: str
    created_at: datetime
    action: Literal["propose", "refine", "reject", "confirm"]
    proposal: MitigationProposal
    reason: str | None = None
    result: RiskView | None = None


class MitigationReview(ImmutableDTO):
    current: MitigationBasis
    events: tuple[MitigationEvent, ...]
    available: bool
    stale: bool
