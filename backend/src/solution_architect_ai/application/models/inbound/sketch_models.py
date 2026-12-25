from datetime import datetime
from typing import Annotated, ClassVar, Self
from uuid import UUID

from pydantic import ConfigDict, Field, StringConstraints, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.diagram_models import DiagramSource
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchGraph,
    SketchKind,
)


class DocumentSketch(DTO):
    version_id: UUID
    graph: SketchGraph
    puml: str
    svg: str
    warnings: tuple[str, ...]


class SketchCommand(DTO):
    operation_id: UUID
    source: DiagramSource
    kind: SketchKind
    instruction: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    parent_sketch_id: UUID | None = None


class SketchView(DTO):
    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True)
    sketch_id: UUID
    message_id: UUID
    task_id: UUID
    chat_id: UUID
    parent_sketch_id: UUID | None
    version: Annotated[int, Field(ge=1)]
    source: DiagramSource
    revision_label: str
    model_digest: str
    kind: SketchKind
    instruction: str
    graph: SketchGraph
    puml: str
    svg_digest: str
    created_at: datetime

    @model_validator(mode="after")
    def validate_artifact_identity(self) -> Self:
        if self.message_id != self.sketch_id or self.kind != self.graph.kind:
            raise ValueError("Sketch identity and generated graph must agree")
        if self.parent_sketch_id == self.sketch_id or (self.parent_sketch_id is None) != (
            self.version == 1
        ):
            raise ValueError("A revision requires a distinct parent and a later version")
        return self
