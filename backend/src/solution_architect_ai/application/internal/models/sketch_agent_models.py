from typing import Annotated

from pydantic import Field

from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchKind,
    SketchLabel,
    SketchNode,
    SketchRecord,
    SketchText,
)


class SketchResponse(SketchRecord):
    kind: SketchKind
    title: SketchLabel
    nodes: Annotated[tuple[SketchNode, ...], Field(min_length=2, max_length=40)]
    edges: Annotated[tuple[SketchEdge, ...], Field(min_length=1, max_length=80)]
    notes: Annotated[tuple[SketchText, ...], Field(max_length=16)]


class ColdStartSketchNode(SketchNode):
    existing_object_id: None = None


class ColdStartSketchResponse(SketchResponse):
    nodes: Annotated[tuple[ColdStartSketchNode, ...], Field(min_length=2, max_length=40)]
