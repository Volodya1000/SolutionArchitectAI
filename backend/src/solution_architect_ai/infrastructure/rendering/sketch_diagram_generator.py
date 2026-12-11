"""Closed diagram projection: all syntax is generated, every user label is escaped."""

from textwrap import shorten, wrap
from typing import Final, Literal

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchGraph,
    SketchNode,
    SketchNodeKind,
)
from solution_architect_ai.application.models.outbound.sketch_models import GeneratedSketch
from solution_architect_ai.application.protocols.outbound.diagram_protocols import DiagramRenderer
from solution_architect_ai.infrastructure.rendering.plantuml_projection import (
    MAX_SOURCE_BYTES,
    PLANTUML_HEADER,
    safe_label,
)
from solution_architect_ai.infrastructure.rendering.svg_sanitization import sanitize_svg

type SketchShape = Literal["rectangle", "component", "node", "actor", "database"]
_SHAPES: Final[dict[SketchNodeKind, SketchShape]] = {
    SketchNodeKind.SYSTEM: "rectangle",
    SketchNodeKind.COMPONENT: "component",
    SketchNodeKind.PLATFORM: "node",
    SketchNodeKind.ACTOR: "actor",
    SketchNodeKind.DATA: "database",
    SketchNodeKind.INTERFACE: "rectangle",
}
_COLORS: Final[dict[SketchNodeKind, str]] = {
    SketchNodeKind.SYSTEM: "#F0EDFF",
    SketchNodeKind.COMPONENT: "#EAF8F1",
    SketchNodeKind.PLATFORM: "#F1EDFA",
    SketchNodeKind.ACTOR: "#F6F3FF",
    SketchNodeKind.DATA: "#E8F6F2",
    SketchNodeKind.INTERFACE: "#F1F5F9",
}
_ARROWS: Final[dict[SketchEdgeKind, str]] = {
    SketchEdgeKind.FLOW: "-[#7863C9]->",
    SketchEdgeKind.CALL: "-[#475569,dashed]->",
    SketchEdgeKind.READ: "-[#4A9D82]->",
    SketchEdgeKind.WRITE: "-[#4A9D82]->",
}


def _wrapped_label(value: str, width: int = 30) -> str:
    return r"\n".join(safe_label(line) for line in wrap(value, width=width))


def _edge_label(edge: SketchEdge) -> str:
    payload: str = shorten(edge.data or edge.label, width=60, placeholder="…")
    details: list[str] = [payload]
    transport: list[str] = [edge.protocol] if edge.protocol else []
    # Short channel notation belongs on the arrow; explanatory prose stays in details.
    if edge.security and len(edge.security) <= 32 and edge.security not in transport:
        transport.append(edge.security)
    if transport:
        details.append(shorten(" · ".join(transport), width=60, placeholder="…"))
    return r"\n".join(_wrapped_label(value, 36) for value in details)


def _edge_metadata(edge: SketchEdge) -> tuple[str, ...]:
    values: tuple[tuple[str, str], ...] = (
        ("label", edge.label),
        ("data", edge.data),
        ("purpose", edge.purpose),
        ("frequency", edge.frequency),
        ("protocol", edge.protocol),
        ("security", edge.security),
        ("condition", edge.condition),
    )
    # Even comment values are escaped: embedded newlines must never become directives.
    return tuple(
        f"' edge {safe_label(edge.id)} {field}: {safe_label(value)}" for field, value in values
    )


def _condition_region(graph: SketchGraph) -> tuple[str, ...]:
    conditions: tuple[SketchEdge, ...] = tuple(edge for edge in graph.edges if edge.condition)
    if not conditions:
        return ()
    nodes: dict[str, SketchNode] = {node.id: node for node in graph.nodes}
    lines: list[str] = ["legend bottom", "**Условия**"]
    edge: SketchEdge
    for edge in conditions:
        participants: str = (
            f"Связь: {edge.label} · {nodes[edge.source].label} → {nodes[edge.target].label}"
        )
        lines.extend(
            (*_legend_lines(participants), *_legend_lines("Условие: " + edge.condition), "")
        )
    return (*lines, "endlegend")


def _legend_lines(value: str) -> tuple[str, ...]:
    # Legends use physical lines; fixed markup keeps a bare 'endlegend' value inert.
    return tuple(f"<color:#234E3B>{safe_label(line)}</color>" for line in wrap(value, width=72))


def project_sketch(graph: SketchGraph) -> str:
    # Revalidate even if a boundary supplied a constructed or deserialized record.
    graph = SketchGraph.model_validate_json(graph.model_dump_json())
    lines: list[str] = [
        *PLANTUML_HEADER,
        "' discussion-sketch light-v2",
        "left to right direction",
        "skinparam nodesep 45",
        "skinparam ranksep 65",
        "skinparam defaultFontSize 13",
        "skinparam ArrowFontSize 12",
        "skinparam roundcorner 10",
        "skinparam rectangleBorderColor #94A3B8",
        "skinparam componentBorderColor #94A3B8",
        "skinparam databaseBorderColor #90BEAA",
        "skinparam legendBackgroundColor #E4F6ED",
        "skinparam legendBorderColor #91C7AE",
        "skinparam legendFontColor #234E3B",
        "skinparam legendFontSize 12",
    ]
    aliases: dict[str, str] = {node.id: "n_" + node.id.encode().hex() for node in graph.nodes}
    node: SketchNode
    for node in graph.nodes:
        lines.append(
            f'{_SHAPES[node.kind]} "{_wrapped_label(node.label)}" as {aliases[node.id]} {_COLORS[node.kind]}'
        )
    edge: SketchEdge
    for edge in graph.edges:
        lines.extend(_edge_metadata(edge))
        lines.append(
            f"{aliases[edge.source]} {_ARROWS[edge.kind]} {aliases[edge.target]} : {_edge_label(edge)}"
        )
    lines.extend((*_condition_region(graph), "@enduml"))
    puml: str = "\n".join(lines) + "\n"
    if len(puml.encode()) > MAX_SOURCE_BYTES:
        raise ArchitectureFailure(
            "diagram_too_large", "Эскиз превышает лимит рендера", status_code=413
        )
    return puml


class SketchDiagramGenerator:
    def __init__(self, diagram_renderer: DiagramRenderer) -> None:
        self.diagram_renderer: DiagramRenderer = diagram_renderer

    async def render(self, graph: SketchGraph) -> GeneratedSketch:
        puml: str = project_sketch(graph)
        svg: str = sanitize_svg(
            await self.diagram_renderer.render(puml),
            provenance="Preliminary discussion sketch; not an accepted architecture revision",
        )
        return GeneratedSketch(puml=puml, svg=svg.encode())
