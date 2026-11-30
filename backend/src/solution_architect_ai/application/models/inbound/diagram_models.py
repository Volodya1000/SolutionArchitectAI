from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.chat_dto import DTO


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


class DiagramNode(DTO):
    marker: str
    instance_id: UUID
    entity_id: UUID
    name: str
    label: str
    kind: str


class DiagramEdge(DiagramNode):
    source_id: UUID
    target_id: UUID
    source_node_id: UUID
    target_node_id: UUID


class DiagramProjection(DTO):
    view_id: UUID
    view_name: str
    profile: Literal["light-v1"]
    puml: str
    nodes: tuple[DiagramNode, ...]
    edges: tuple[DiagramEdge, ...]


class DiagramView(DTO):
    message_id: UUID
    task_id: UUID
    source: DiagramSource
    revision_label: str
    model_digest: str
    projection: DiagramProjection
    svg_digest: str


class DiagramChoice(DTO):
    source: DiagramSource
    label: str


class DiagramViewChoice(DTO):
    id: UUID
    name: str


class DiagramViews(DTO):
    views: tuple[DiagramViewChoice, ...]
