"""Deterministic, deliberately closed PlantUML profile. Never accepts diagram code."""

from typing import Final, Literal
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramEdge,
    DiagramNode,
    DiagramProjection,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
    View,
    ViewEdge,
    ViewNode,
)
from solution_architect_ai.domain.architecture.validation import validate_model

_SHAPES: Final[dict[str, str]] = {
    "system": "rectangle",
    "component": "component",
    "platform": "node",
    "actor": "actor",
    "data": "database",
    "interface": "rectangle",
}


def safe_label(value: str) -> str:
    # PlantUML's Unicode escapes prevent Creole, URLs, sprites, quotes and directives.
    # Preserve letters (including Cyrillic), digits and spaces for readable source.
    return "".join(c if c.isalnum() or c == " " else f"<U+{ord(c):04X}>" for c in value)


def project_diagram(
    model: ArchitectureModel, view_id: UUID, profile: Literal["light-v1"]
) -> DiagramProjection:
    if not validate_model(model).valid:
        raise ArchitectureFailure("diagram_invalid_model", "Снимок структурно некорректен")
    view: View | None = next((v for v in model.views if v.id == view_id), None)
    if view is None:
        raise ArchitectureFailure(
            "diagram_view_missing", "Вид отсутствует в выбранной редакции", status_code=404
        )
    if len(view.nodes) + len(view.edges) + len(view.references) > 400:
        raise ArchitectureFailure(
            "diagram_too_large", "Вид превышает лимит 400 элементов", status_code=413
        )
    objects: dict[UUID, ArchitectureObject] = {o.id: o for o in model.objects}
    relationships: dict[UUID, Relationship] = {r.id: r for r in model.relationships}
    nodes: tuple[DiagramNode, ...] = tuple(
        _node(node, objects[node.object_id], index)
        for index, node in enumerate(sorted(view.nodes, key=lambda n: n.id), 1)
    )
    edges: tuple[DiagramEdge, ...] = tuple(
        _edge(edge, relationships[edge.relationship_id], index)
        for index, edge in enumerate(sorted(view.edges, key=lambda e: e.id), 1)
    )
    lines: list[str] = [
        "@startuml",
        "' saa-projector light-v1; automatic layout",
        "skinparam backgroundColor #FFFFFF",
        "skinparam defaultFontName SansSerif",
        "skinparam defaultFontColor #172033",
        "skinparam shadowing false",
        "skinparam componentStyle rectangle",
        "skinparam ArrowColor #334155",
        "skinparam defaultTextAlignment center",
        "skinparam wrapWidth 180",
        "title " + safe_label(view.name),
    ]
    for node in nodes:
        lines.append(
            f'{_SHAPES[node.kind]} "{node.marker}: {safe_label(node.label)}" as n_{node.instance_id.hex}'
        )
        lines.append(f"' {node.marker} instance={node.instance_id} object={node.entity_id}")
    for edge in edges:
        lines.append(
            f"n_{edge.source_node_id.hex} --> n_{edge.target_node_id.hex} : {edge.marker}: {safe_label(edge.label)}"
        )
        lines.append(
            f"' {edge.marker} instance={edge.instance_id} relationship={edge.entity_id} source={edge.source_id} target={edge.target_id}"
        )
    # Includes are references, not recursive expansion or external !include.
    for reference in sorted(view.references, key=lambda r: r.id):
        target: View = next(v for v in model.views if v.id == reference.target_view_id)
        lines.append(
            f'rectangle "Включённый вид: {safe_label(target.name)}" as v_{reference.id.hex}'
        )
        lines.append(f"' include instance={reference.id} view={target.id}")
    lines.append("@enduml")
    puml: str = "\n".join(lines) + "\n"
    if len(puml.encode()) > 100_000:
        raise ArchitectureFailure("diagram_too_large", "Исходник превышает 100 КБ", status_code=413)
    return DiagramProjection(
        view_id=view.id, view_name=view.name, profile=profile, puml=puml, nodes=nodes, edges=edges
    )


def _node(node: ViewNode, obj: ArchitectureObject, index: int) -> DiagramNode:
    return DiagramNode(
        marker=f"N{index}",
        instance_id=node.id,
        entity_id=obj.id,
        name=obj.name,
        label=node.label_override if node.label_override is not None else obj.name,
        kind=obj.kind.value,
    )


def _edge(edge: ViewEdge, relation: Relationship, index: int) -> DiagramEdge:
    return DiagramEdge(
        marker=f"E{index}",
        instance_id=edge.id,
        entity_id=relation.id,
        name=relation.name,
        label=edge.label_override if edge.label_override is not None else relation.name,
        kind=relation.kind.value,
        source_id=relation.source_id,
        target_id=relation.target_id,
        source_node_id=edge.source_node_id,
        target_node_id=edge.target_node_id,
    )
