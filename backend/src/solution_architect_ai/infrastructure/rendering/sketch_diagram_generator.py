"""Closed diagram projection: all syntax is generated, every user label is escaped."""

from textwrap import wrap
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
    details: list[str] = [edge.label]
    seen: set[str] = {edge.label.casefold().strip()}
    values: tuple[tuple[str, str], ...] = (
        ("Данные: ", edge.data),
        ("Назначение: ", edge.purpose),
        ("Условие: ", edge.condition),
        ("", edge.protocol),
        ("", edge.frequency),
        ("", edge.security),
    )
    prefix: str
    value: str
    for prefix, value in values:
        normalized: str = value.casefold().strip()
        if normalized and normalized not in seen:
            details.append(prefix + value)
            seen.add(normalized)
    return r"\n".join(_wrapped_label(value, 36) for value in details)


def project_sketch(graph: SketchGraph) -> str:
    # Revalidate even if a boundary supplied a constructed or deserialized record.
    graph = SketchGraph.model_validate_json(graph.model_dump_json())
    lines: list[str] = [
        *PLANTUML_HEADER,
        "' discussion-sketch light-v1",
        "left to right direction",
        "skinparam nodesep 45",
        "skinparam ranksep 65",
        "skinparam defaultFontSize 13",
        "skinparam ArrowFontSize 11",
        "skinparam roundcorner 10",
        "skinparam rectangleBorderColor #94A3B8",
        "skinparam componentBorderColor #94A3B8",
        "skinparam databaseBorderColor #90BEAA",
    ]
    aliases: dict[str, str] = {node.id: "n_" + node.id.encode().hex() for node in graph.nodes}
    node: SketchNode
    for node in graph.nodes:
        lines.append(
            f'{_SHAPES[node.kind]} "{_wrapped_label(node.label)}" as {aliases[node.id]} {_COLORS[node.kind]}'
        )
    edge: SketchEdge
    for edge in graph.edges:
        lines.append(
            f"{aliases[edge.source]} {_ARROWS[edge.kind]} {aliases[edge.target]} : {_edge_label(edge)}"
        )
    lines.append("@enduml")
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
