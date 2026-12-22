"""Deterministic, deliberately closed PlantUML profile. Never accepts diagram code."""

from textwrap import wrap
from typing import Final, Literal
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramEdge,
    DiagramNode,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
    ViewEdge,
    ViewNode,
)
from solution_architect_ai.domain.architecture.validation import validate_model

MAX_SOURCE_BYTES: Final[int] = 100_000
MAX_VIEW_ELEMENTS: Final[int] = 400
PLANTUML_HEADER: Final[tuple[str, ...]] = (
    "@startuml",
    "' saa-projector light-v1 / ArchiMate VIEW-01; automatic layout",
    "skinparam backgroundColor #FFFFFF",
    "skinparam defaultFontName SansSerif",
    "skinparam defaultFontColor #172033",
    "skinparam hyperlinkColor #172033",
    "skinparam hyperlinkUnderline false",
    "skinparam shadowing false",
    "skinparam nodesep 34",
    "skinparam ranksep 48",
    "skinparam ArrowColor #334155",
    "skinparam defaultTextAlignment center",
    "skinparam wrapWidth 180",
)
PLANTUML_END: Final[str] = "@enduml"

_SYMBOLS: Final[dict[ObjectKind, tuple[str, str]]] = {
    ObjectKind.SYSTEM: ("#C5F1FF", "application-component"),
    ObjectKind.COMPONENT: ("#C5F1FF", "application-component"),
    ObjectKind.PLATFORM: ("#C9FFC9", "technology-system-software"),
    ObjectKind.ACTOR: ("#FFF2B2", "business-actor"),
    ObjectKind.DATA: ("#C5F1FF", "application-data-object"),
    ObjectKind.INTERFACE: ("#C5F1FF", "application-interface"),
}


def archimate_element(kind: ObjectKind, alias: str, text: str) -> str:
    # Built-in PlantUML symbols keep the source portable under SANDBOX, without includes.
    color: str
    symbol: str
    color, symbol = _SYMBOLS[kind]
    label: str = r"\n".join(safe_label(line) for line in wrap(text, width=28))
    return f'archimate {color} "{label}" as {alias} <<{symbol}>>'


def _arrow(relation: Relationship, objects: dict[UUID, ArchitectureObject]) -> str:
    if relation.kind == RelationshipKind.DATA_FLOW:
        # The snapshot already encodes the sender and recipient, even for reads.
        if ObjectKind.DATA in (objects[relation.source_id].kind, objects[relation.target_id].kind):
            return "-[dotted]->"
        return "-[dashed]->>"
    if relation.kind == RelationshipKind.INTERACTION:
        return "-->"
    return "--"


def safe_label(value: str) -> str:
    # PlantUML's Unicode escapes prevent Creole, URLs, sprites, quotes and directives.
    # Preserve letters (including Cyrillic), digits and spaces for readable source.
    return "".join(c if c.isalnum() or c == " " else f"<U+{ord(c):04X}>" for c in value)


def _node_lines(
    nodes: tuple[DiagramNode, ...], objects: dict[UUID, ArchitectureObject]
) -> list[str]:
    # A system boundary is context, not an extra participant or a new relationship.
    groups: dict[UUID | None, list[DiagramNode]] = {}
    for node in nodes:
        owner: UUID | None = objects[node.entity_id].owner_id
        grouped: bool = (
            node.kind == ObjectKind.COMPONENT
            and owner is not None
            and objects[owner].kind == ObjectKind.SYSTEM
        )
        groups.setdefault(owner if grouped else None, []).append(node)
    lines: list[str] = []
    for system_id, members in groups.items():
        if system_id is not None:
            lines.append(
                f'rectangle "{safe_label(objects[system_id].name)}" as scope_{system_id.hex} {{'
            )
        for member in members:
            lines.append(
                archimate_element(member.kind, "n_" + member.instance_id.hex, member.label)
            )
            lines.append(
                f"' {member.marker} instance={member.instance_id} object={member.entity_id}"
            )
        if system_id is not None:
            lines.append("}")
    return lines


def project_diagram(
    model: ArchitectureModel,
    view_id: UUID,
    profile: Literal["light-v1"],
    source_identity: DiagramSourceIdentity,
) -> PlantUMLProjection:
    if not validate_model(model).valid:
        raise ArchitectureFailure("diagram_invalid_model", "Снимок структурно некорректен")
    view: View | None = next((v for v in model.views if v.id == view_id), None)
    if view is None:
        raise ArchitectureFailure(
            "diagram_view_missing", "Вид отсутствует в выбранной редакции", status_code=404
        )
    if len(view.nodes) + len(view.edges) + len(view.references) > MAX_VIEW_ELEMENTS:
        raise ArchitectureFailure(
            "diagram_too_large",
            f"Вид превышает лимит {MAX_VIEW_ELEMENTS} элементов",
            status_code=413,
        )
    objects: dict[UUID, ArchitectureObject] = {o.id: o for o in model.objects}
    relationships: dict[UUID, Relationship] = {r.id: r for r in model.relationships}
    nodes: tuple[DiagramNode, ...] = tuple(
        _node(node, objects[node.object_id], index)
        for index, node in enumerate(sorted(view.nodes, key=lambda n: n.id), 1)
    )
    edges: tuple[DiagramEdge, ...] = tuple(
        _edge(edge, relationships[edge.relationship_id], index, objects)
        for index, edge in enumerate(sorted(view.edges, key=lambda e: e.id), 1)
    )
    lines: list[str] = [
        PLANTUML_HEADER[0],
        f"' task={source_identity.task_id} view={view_id} model_digest={source_identity.model_digest}",
        f"' {source_identity.revision_label}",
        *PLANTUML_HEADER[1:],
        "title " + safe_label(view.name),
    ]
    lines.extend(_node_lines(nodes, objects))
    for edge in edges:
        arrow: str = _arrow(relationships[edge.entity_id], objects)
        lines.append(
            f"n_{edge.source_node_id.hex} {arrow} n_{edge.target_node_id.hex} : [[saa:edge:{edge.instance_id.hex} {safe_label(edge.label) or '<U+200B>'}]]"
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
    lines.append(PLANTUML_END)
    puml: str = "\n".join(lines) + "\n"
    if len(puml.encode()) > MAX_SOURCE_BYTES:
        raise ArchitectureFailure(
            "diagram_too_large", f"Исходник превышает {MAX_SOURCE_BYTES} байт", status_code=413
        )
    return PlantUMLProjection(
        view_id=view.id, view_name=view.name, profile=profile, puml=puml, nodes=nodes, edges=edges
    )


def _node(node: ViewNode, obj: ArchitectureObject, index: int) -> DiagramNode:
    return DiagramNode(
        marker=f"N{index}",
        instance_id=node.id,
        entity_id=obj.id,
        name=obj.name,
        label=node.label_override if node.label_override is not None else obj.name,
        kind=obj.kind,
    )


def _edge(
    edge: ViewEdge, relation: Relationship, index: int, objects: dict[UUID, ArchitectureObject]
) -> DiagramEdge:
    return DiagramEdge(
        marker=f"E{index}",
        instance_id=edge.id,
        entity_id=relation.id,
        name=relation.name,
        label=interaction_label(
            edge.label_override if edge.label_override is not None else relation.name,
            relation,
            objects,
        ),
        kind=relation.kind,
        source_id=relation.source_id,
        target_id=relation.target_id,
        source_node_id=edge.source_node_id,
        target_node_id=edge.target_node_id,
    )


def interaction_label(
    label: str, relation: Relationship, objects: dict[UUID, ArchitectureObject]
) -> str:
    if relation.kind == RelationshipKind.DATA_FLOW:
        data_names: list[str] = [
            objects[key].name for key in relation.semantics.data_ids if key in objects
        ]
        return " · ".join(dict.fromkeys([label, *data_names]))
    if relation.kind != RelationshipKind.INTERACTION or relation.semantics.interface_id is None:
        return label
    interface: ArchitectureObject | None = objects.get(relation.semantics.interface_id)
    if interface is None:
        return label
    properties: dict[str, str] = {
        item.name: str(item.value)
        for item in interface.attributes
        if item.name in {"protocol", "port", "security"} and item.value is not None
    }
    transport: str = "/".join(properties[key] for key in ("protocol", "port") if key in properties)
    return " · ".join(
        value
        for value in (label, interface.name, transport, properties.get("security", ""))
        if value
    )
