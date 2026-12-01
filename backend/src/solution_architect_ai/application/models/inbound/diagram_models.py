from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.domain.architecture.model import ObjectKind, RelationshipKind


class DraftDiagramSource(DTO):
    kind: Literal["draft"] = "draft"
    version: Annotated[int, Field(ge=1)]
    digest: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class GitDiagramSource(DTO):
    kind: Literal["git"] = "git"
    sha: Annotated[str, Field(pattern="^[0-9a-f]{40}$")]


type DiagramSource = Annotated[DraftDiagramSource | GitDiagramSource, Field(discriminator="kind")]


class DiagramCommand(DTO):
    operation_id: UUID
    source: DiagramSource
    view_id: UUID
    profile: Literal["light-v1"] = "light-v1"


class DiagramEntry(DTO):
    marker: str
    instance_id: UUID
    entity_id: UUID
    name: str
    label: str


class DiagramNode(DiagramEntry):
    kind: ObjectKind


class DiagramEdge(DiagramEntry):
    kind: RelationshipKind
    source_id: UUID
    target_id: UUID
    source_node_id: UUID
    target_node_id: UUID


class DiagramManifest(DTO):
    view_id: UUID
    view_name: str
    profile: Literal["light-v1"]
    nodes: tuple[DiagramNode, ...]
    edges: tuple[DiagramEdge, ...]


class PlantUMLProjection(DiagramManifest):
    puml: str


class DiagramView(DTO):
    message_id: UUID
    task_id: UUID
    source: DiagramSource
    revision_label: str
    model_digest: str
    projection: PlantUMLProjection
    svg_digest: str


class DiagramChoice(DTO):
    source: DiagramSource
    label: str


class DiagramViewChoice(DTO):
    id: UUID
    name: str


class DiagramViews(DTO):
    views: tuple[DiagramViewChoice, ...]
