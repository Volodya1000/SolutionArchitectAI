"""Immutable discussion sketches, deliberately separate from editable architecture models."""

from enum import StrEnum
from typing import Annotated, ClassVar, Self
from uuid import UUID

from pydantic import ConfigDict, Field, StringConstraints, model_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.domain.architecture.common import SubjectRef
from solution_architect_ai.domain.architecture.requirements import SourcePin

type SketchKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]
type SketchLabel = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
]
type SketchText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class SketchKind(StrEnum):
    DATA_FLOW = "data_flow"
    INTERSYSTEM = "intersystem"


class SketchNodeKind(StrEnum):
    SYSTEM = "system"
    COMPONENT = "component"
    PLATFORM = "platform"
    ACTOR = "actor"
    DATA = "data"
    INTERFACE = "interface"


class SketchEdgeKind(StrEnum):
    FLOW = "flow"
    CALL = "call"
    READ = "read"
    WRITE = "write"


class SketchRecord(DTO):
    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True)


class SketchEvidence(SketchRecord):
    ref: Annotated[str, Field(pattern=r"^S[1-9][0-9]*$")]
    quote: Annotated[str, Field(min_length=1, max_length=2000)]


class SketchSource(SketchRecord):
    ref: Annotated[str, Field(pattern=r"^S[1-9][0-9]*$")]
    text: Annotated[str, Field(min_length=1, max_length=20000)]
    pin: SourcePin | None = None
    subject: SubjectRef | None = None

    @model_validator(mode="after")
    def require_origin(self) -> Self:
        if (self.pin is None) == (self.subject is None):
            raise ValueError("A sketch source must have exactly one immutable origin")
        return self


class SketchNode(SketchRecord):
    id: SketchKey
    kind: SketchNodeKind
    label: SketchLabel
    description: SketchText
    existing_object_id: UUID | None = None
    evidence: Annotated[tuple[SketchEvidence, ...], Field(min_length=1, max_length=8)]


class SketchEdge(SketchRecord):
    id: SketchKey
    source: SketchKey
    target: SketchKey
    kind: SketchEdgeKind
    label: SketchLabel
    data: Annotated[str, Field(max_length=300)] = ""
    purpose: Annotated[str, Field(max_length=500)] = ""
    frequency: Annotated[str, Field(max_length=180)] = ""
    protocol: Annotated[str, Field(max_length=180)] = ""
    security: Annotated[str, Field(max_length=300)] = ""
    condition: Annotated[str, Field(max_length=300)] = ""
    evidence: Annotated[tuple[SketchEvidence, ...], Field(min_length=1, max_length=8)]


class SketchGraph(SketchRecord):
    kind: SketchKind
    title: SketchLabel
    nodes: Annotated[tuple[SketchNode, ...], Field(min_length=2, max_length=40)]
    edges: Annotated[tuple[SketchEdge, ...], Field(min_length=1, max_length=80)]
    sources: Annotated[tuple[SketchSource, ...], Field(min_length=1, max_length=512)]
    notes: Annotated[tuple[SketchText, ...], Field(max_length=16)] = ()

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        nodes: dict[str, SketchNode] = {node.id: node for node in self.nodes}
        sources: dict[str, SketchSource] = {source.ref: source for source in self.sources}
        if len(nodes) != len(self.nodes) or len(sources) != len(self.sources):
            raise ValueError("Duplicate node or source key")
        if len({edge.id for edge in self.edges}) != len(self.edges):
            raise ValueError("Duplicate edge key")
        _validate_evidence((*self.nodes, *self.edges), sources)
        _validate_edges(self.edges, nodes)
        return self


def _validate_evidence(
    items: tuple[SketchNode | SketchEdge, ...], sources: dict[str, SketchSource]
) -> None:
    item: SketchNode | SketchEdge
    citation: SketchEvidence
    for item in items:
        for citation in item.evidence:
            source: SketchSource | None = sources.get(citation.ref)
            if source is None or citation.quote not in source.text:
                raise ValueError("Sketch citation does not match its source")


def _validate_edges(edges: tuple[SketchEdge, ...], nodes: dict[str, SketchNode]) -> None:
    edge: SketchEdge
    for edge in edges:
        if edge.source not in nodes or edge.target not in nodes or edge.source == edge.target:
            raise ValueError("Sketch edge has invalid endpoints")
        _validate_direction(edge, nodes)


def _validate_direction(edge: SketchEdge, nodes: dict[str, SketchNode]) -> None:
    source_data: bool = nodes[edge.source].kind == SketchNodeKind.DATA
    target_data: bool = nodes[edge.target].kind == SketchNodeKind.DATA
    if edge.kind == SketchEdgeKind.READ and (not source_data or target_data):
        raise ValueError("Read direction must be stored data to its consumer")
    if edge.kind == SketchEdgeKind.WRITE and (source_data or not target_data):
        raise ValueError("Write direction must be producer to stored data")
    if edge.kind == SketchEdgeKind.CALL and (source_data or target_data):
        raise ValueError("A call connects its initiator and receiving participant")
