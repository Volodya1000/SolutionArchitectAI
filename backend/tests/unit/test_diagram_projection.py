from dataclasses import replace
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramNode,
    DraftDiagramSource,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
    ViewEdge,
    ViewFolder,
    ViewNode,
)
from solution_architect_ai.infrastructure.rendering.plantuml_projection import (
    project_diagram,
)


def uid(number: int) -> UUID:
    return UUID(int=number)


def model() -> ArchitectureModel:
    provenance: Provenance = Provenance("manual", "Архитектор", basis=("Демонстрация",))
    return ArchitectureModel(
        uid(1),
        "Модель",
        objects=(
            ArchitectureObject(uid(2), "Общий сервис", ObjectKind.COMPONENT, provenance),
            ArchitectureObject(uid(3), "Общий сервис", ObjectKind.DATA, provenance),
        ),
        relationships=(
            Relationship(uid(4), "Данные", RelationshipKind.DATA_FLOW, uid(3), uid(2), provenance),
            Relationship(uid(5), "Вызов", RelationshipKind.INTERACTION, uid(2), uid(3), provenance),
        ),
        folders=(ViewFolder(uid(6), "Виды"),),
        tree_order=(uid(6), uid(7), uid(11)),
        views=(
            View(
                uid(7),
                "Потоки",
                uid(6),
                "data_flow",
                nodes=(ViewNode(uid(8), uid(2)), ViewNode(uid(9), uid(3))),
                edges=(ViewEdge(uid(10), uid(4), uid(9), uid(8)),),
            ),
            View(
                uid(11),
                "Взаимодействия",
                uid(6),
                "interaction",
                nodes=(ViewNode(uid(12), uid(2)), ViewNode(uid(13), uid(3))),
                edges=(ViewEdge(uid(14), uid(5), uid(12), uid(13)),),
            ),
        ),
    )


def test_two_views_keep_instance_identity_and_opposite_semantic_directions() -> None:
    source: ArchitectureModel = model()
    flow: PlantUMLProjection = project_diagram(source, uid(7), "light-v1", identity())
    calls: PlantUMLProjection = project_diagram(source, uid(11), "light-v1", identity())
    assert [(n.instance_id, n.entity_id, n.name) for n in flow.nodes] == [
        (uid(8), uid(2), "Общий сервис"),
        (uid(9), uid(3), "Общий сервис"),
    ]
    assert [(n.instance_id, n.entity_id) for n in calls.nodes] == [
        (uid(12), uid(2)),
        (uid(13), uid(3)),
    ]
    assert [
        (e.instance_id, e.entity_id, e.source_id, e.target_id, e.source_node_id, e.target_node_id)
        for e in flow.edges
    ] == [(uid(10), uid(4), uid(3), uid(2), uid(9), uid(8))]
    assert [(e.entity_id, e.source_id, e.target_id) for e in calls.edges] == [
        (uid(5), uid(2), uid(3))
    ]
    assert (
        'archimate #C5F1FF "Общий сервис" as n_' + uid(8).hex + " <<application-component>>"
        in flow.puml
    )
    assert (
        'archimate #C5F1FF "Общий сервис" as n_' + uid(9).hex + " <<application-data-object>>"
        in flow.puml
    )
    assert f"n_{uid(9).hex} -[dotted]-> n_{uid(8).hex}" in flow.puml
    assert f"n_{uid(12).hex} --> n_{uid(13).hex}" in calls.puml
    assert flow == project_diagram(source, uid(7), "light-v1", identity())
    assert "Данные" in flow.puml
    assert "Вызов" in calls.puml


def test_component_transfer_uses_flow_not_access() -> None:
    source: ArchitectureModel = model()
    source = replace(
        source, objects=(source.objects[0], replace(source.objects[1], kind=ObjectKind.SYSTEM))
    )
    result: PlantUMLProjection = project_diagram(source, uid(7), "light-v1", identity())
    assert f"n_{uid(9).hex} -[dashed]->> n_{uid(8).hex}" in result.puml


def test_archimate_boundary_groups_only_components_with_a_known_system_owner() -> None:
    source: ArchitectureModel = model()
    system: ArchitectureObject = replace(
        source.objects[0], id=uid(20), name="Музей", kind=ObjectKind.SYSTEM
    )
    source = replace(
        source, objects=(replace(source.objects[0], owner_id=system.id), source.objects[1], system)
    )
    result: PlantUMLProjection = project_diagram(source, uid(7), "light-v1", identity())
    boundary: str = result.puml.split(f'rectangle "Музей" as scope_{system.id.hex} {{')[1].split(
        "}"
    )[0]
    assert f"as n_{uid(8).hex} " in boundary
    assert f"as n_{uid(9).hex} " not in boundary
    assert len(result.nodes) == 2


def test_projection_rejects_invalid_structure_and_missing_view() -> None:
    source: ArchitectureModel = model()
    with pytest.raises(ArchitectureFailure, match="структур"):
        project_diagram(replace(source, objects=()), uid(7), "light-v1", identity())
    with pytest.raises(ArchitectureFailure, match="Вид"):
        project_diagram(source, uid(99), "light-v1", identity())


def test_labels_cannot_become_plantuml_code_or_links() -> None:
    source: ArchitectureModel = model()
    malicious: str = 'Русский "\\\n@enduml\n!include https://evil/x\n[[https://evil]] <img:evil>'
    source = replace(
        source,
        objects=(replace(source.objects[0], name=malicious), source.objects[1]),
        relationships=(replace(source.relationships[0], name=malicious), source.relationships[1]),
    )
    result: PlantUMLProjection = project_diagram(source, uid(7), "light-v1", identity())
    assert result.puml.count("\n@enduml") == 1
    assert "\n!include" not in result.puml
    assert "[[https" not in result.puml
    assert "<img:" not in result.puml
    assert result.nodes[0].name == malicious


def test_labels_keep_subject_numbers_and_uuid_identity_through_rename() -> None:
    source: ArchitectureModel = model()
    renamed: ArchitectureModel = replace(
        source,
        objects=tuple(replace(obj, name="N3: API 2") for obj in source.objects),
        relationships=tuple(
            replace(link, name="E5: Передача 2026") for link in source.relationships
        ),
    )
    for view_id in (uid(7), uid(11)):
        before: PlantUMLProjection = project_diagram(source, view_id, "light-v1", identity())
        after: PlantUMLProjection = project_diagram(renamed, view_id, "light-v1", identity())
        assert '"Общий сервис" as n_' in before.puml
        assert '"N1:' not in before.puml
        assert '"N2:' not in before.puml
        assert ": E1:" not in before.puml
        for node in before.nodes:
            assert f"as n_{node.instance_id.hex}" in after.puml
        for edge in before.edges:
            assert f"[[saa:edge:{edge.instance_id.hex} " in after.puml
        assert '"N3<U+003A> API 2"' in after.puml
        assert "E5<U+003A> Передача 2026" in after.puml


def test_manifest_kinds_use_separate_domain_enums_and_keep_wire_values() -> None:
    projection: PlantUMLProjection = project_diagram(model(), uid(7), "light-v1", identity())
    assert projection.nodes[0].kind is ObjectKind.COMPONENT
    assert projection.edges[0].kind is RelationshipKind.DATA_FLOW
    assert not isinstance(projection.edges[0], DiagramNode)
    assert PlantUMLProjection.model_validate_json(projection.model_dump_json()) == projection
    assert projection.model_dump(mode="json")["nodes"][0]["kind"] == "component"
    with pytest.raises(ValidationError, match="kind"):
        DiagramNode.model_validate({**projection.nodes[0].model_dump(), "kind": "data_flow"})


def identity() -> DiagramSourceIdentity:
    return DiagramSourceIdentity(
        uid(20),
        DraftDiagramSource(version=1, digest="a" * 64),
        "Черновик №1 · aaaaaaaaaaaa",
        "a" * 64,
    )
