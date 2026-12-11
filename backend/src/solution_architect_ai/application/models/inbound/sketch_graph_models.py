"""Immutable discussion sketches, deliberately separate from editable architecture models."""

from enum import StrEnum
from typing import Annotated, ClassVar, Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, StringConstraints, model_validator

from solution_architect_ai.application.errors.sketch_errors import (
    SketchGraphIssue,
    SketchGraphViolation,
)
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
        if len(nodes) != len(self.nodes):
            raise SketchGraphViolation("nodes.id", SketchGraphIssue.DUPLICATE_NODE_KEY)
        if len(sources) != len(self.sources):
            raise SketchGraphViolation("sources.ref", SketchGraphIssue.DUPLICATE_SOURCE_REF)
        if len({edge.id for edge in self.edges}) != len(self.edges):
            raise SketchGraphViolation("edges.id", SketchGraphIssue.DUPLICATE_EDGE_KEY)
        _validate_evidence(self.nodes, sources, "nodes")
        _validate_evidence(self.edges, sources, "edges")
        _validate_edges(self.edges, nodes)
        return self


def _validate_evidence(
    items: tuple[SketchNode | SketchEdge, ...],
    sources: dict[str, SketchSource],
    collection: Literal["nodes", "edges"],
) -> None:
    item: SketchNode | SketchEdge
    index: int
    for index, item in enumerate(items):
        _validate_citations(item.evidence, sources, f"{collection}.{index}.evidence")


def _validate_citations(
    citations: tuple[SketchEvidence, ...], sources: dict[str, SketchSource], path: str
) -> None:
    citation: SketchEvidence
    index: int
    for index, citation in enumerate(citations):
        source: SketchSource | None = sources.get(citation.ref)
        if source is None:
            raise SketchGraphViolation(f"{path}.{index}.ref", SketchGraphIssue.UNKNOWN_SOURCE_REF)
        if citation.quote not in source.text:
            raise SketchGraphViolation(
                f"{path}.{index}.quote", SketchGraphIssue.QUOTE_NOT_IN_SOURCE
            )


def _validate_edges(edges: tuple[SketchEdge, ...], nodes: dict[str, SketchNode]) -> None:
    edge: SketchEdge
    index: int
    for index, edge in enumerate(edges):
        path: str = f"edges.{index}"
        _validate_endpoints(edge, nodes, path)
        _validate_direction(edge, nodes, path)


def _validate_endpoints(edge: SketchEdge, nodes: dict[str, SketchNode], path: str) -> None:
    if edge.source not in nodes:
        raise SketchGraphViolation(path + ".source", SketchGraphIssue.EDGE_SOURCE_MISSING)
    if edge.target not in nodes:
        raise SketchGraphViolation(path + ".target", SketchGraphIssue.EDGE_TARGET_MISSING)
    if edge.source == edge.target:
        raise SketchGraphViolation(path + ".target", SketchGraphIssue.SELF_REFERENCE)


def _validate_direction(edge: SketchEdge, nodes: dict[str, SketchNode], path: str) -> None:
    source_data: bool = nodes[edge.source].kind == SketchNodeKind.DATA
    target_data: bool = nodes[edge.target].kind == SketchNodeKind.DATA
    if edge.kind == SketchEdgeKind.READ and (not source_data or target_data):
        raise SketchGraphViolation(path + ".kind", SketchGraphIssue.READ_DIRECTION)
    if edge.kind == SketchEdgeKind.WRITE and (source_data or not target_data):
        raise SketchGraphViolation(path + ".kind", SketchGraphIssue.WRITE_DIRECTION)
    if edge.kind == SketchEdgeKind.CALL and (source_data or target_data):
        raise SketchGraphViolation(path + ".kind", SketchGraphIssue.CALL_DIRECTION)
