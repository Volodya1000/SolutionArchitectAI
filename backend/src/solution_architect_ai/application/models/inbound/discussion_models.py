from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.diagram_models import DiagramSource
from solution_architect_ai.application.models.inbound.formal_check_models import (
    CheckDiscussionContext,
)


class RequirementSubject(DTO):
    kind: Literal["requirement"]
    run_id: UUID
    requirement_id: UUID


class SourceSubject(DTO):
    kind: Literal["source"]
    version_id: UUID
    fragment_id: UUID
    analysis_id: UUID | None = None


class DecisionSubject(DTO):
    kind: Literal["decision"]
    decision_id: UUID
    version: Annotated[int, Field(ge=1)]


class ModelDataSubject(DTO):
    kind: Literal["model_data"]
    source: DiagramSource
    subject_id: UUID
    view_id: UUID
    design_scope: Literal["data_flows", "interactions"] = "data_flows"


class ArchitectureCheckSubject(DTO):
    kind: Literal["architecture_check"]
    source: DiagramSource
    run_id: UUID
    check_id: UUID


type DiscussionSubject = Annotated[
    RequirementSubject
    | SourceSubject
    | DecisionSubject
    | ModelDataSubject
    | ArchitectureCheckSubject,
    Field(discriminator="kind"),
]


class CreateDiscussion(DTO):
    operation_id: UUID
    subject: DiscussionSubject


class DiscussionView(DTO):
    chat_id: UUID
    kind: Literal["requirement", "source", "decision", "model_data", "architecture_check"]
    title: str
    analysis_id: UUID | None
    requirement_id: UUID | None
    version_id: UUID | None
    fragment_id: UUID | None
    version_ids: list[UUID]
    history_id: UUID | None
    backlink: str

    decision_id: UUID | None = None
    draft_version: int | None = None
    model_source: DiagramSource | None = None
    model_subject_id: UUID | None = None
    model_view_id: UUID | None = None
    model_design_scope: Literal["data_flows", "interactions"] | None = None
    architecture_check: CheckDiscussionContext | None = None
