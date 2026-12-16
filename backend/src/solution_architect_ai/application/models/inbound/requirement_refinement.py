from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef

type RefinementText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
]


class RefinementContent(DTO):
    text: RefinementText
    reason: RefinementText
    scope: RefinementText
    conditions: RefinementText
    divergence: RefinementText
    open_remainder: RefinementText


class RefinementAnchor(DTO):
    id: UUID
    run_id: UUID
    requirement_id: UUID
    revision: int
    content: RefinementContent
    source_versions: list[SourceRef]


class RefinementBasis(DTO):
    analysis: ClarificationView
    requirement_id: UUID
    sources: list[SourceRef]
    previous_id: UUID | None
    previous_text: str
    sources_current: bool
    related_refinements: list[RefinementAnchor] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )


class RefinementAudit(DTO):
    operation_id: UUID
    author_id: UUID
    author: str
    created_at: datetime


class RequirementRefinement(RefinementAudit):
    id: UUID
    task_id: UUID
    chat_id: UUID
    revision: Annotated[int, Field(ge=1)]
    basis: RefinementBasis
    content: RefinementContent


class RefinementCommand(DTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=0)]


class PrepareRefinement(RefinementCommand):
    action: Literal["prepare"]
    last_message_id: UUID


class RefineRequirement(RefinementCommand):
    action: Literal["refine"]
    proposal_id: UUID
    content: RefinementContent


class AcceptRefinement(RefinementCommand):
    action: Literal["accept"]
    proposal_id: UUID


class RejectRefinement(RefinementCommand):
    action: Literal["reject"]
    proposal_id: UUID
    reason: RefinementText


type RefinementAction = Annotated[
    PrepareRefinement | RefineRequirement | AcceptRefinement | RejectRefinement,
    Field(discriminator="action"),
]


class RefinementEvent(RefinementAudit):
    version: int
    proposal_id: UUID
    status: Literal["proposed", "rejected", "accepted"]
    basis: RefinementBasis
    message_ids: tuple[UUID, ...]
    content: RefinementContent
    origin: Literal["model", "architect"] = "architect"
    model_name: str | None = None
    reason: str | None = None
    receipt: RequirementRefinement | None = None


class RefinementReview(DTO):
    version: int
    current: bool
    basis: RefinementBasis
    events: list[RefinementEvent]
    history: list[RefinementEvent] = Field(default_factory=list)
    last_message_id: UUID | None
