from dataclasses import replace
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.diagram_projection import (
    project_diagram,
)
from solution_architect_ai.application.models.inbound.diagram_models import DiagramProjection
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
    flow: DiagramProjection = project_diagram(source, uid(7), "light-v1")
    calls: DiagramProjection = project_diagram(source, uid(11), "light-v1")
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
    assert f"n_{uid(9).hex} --> n_{uid(8).hex}" in flow.puml
    assert f"n_{uid(12).hex} --> n_{uid(13).hex}" in calls.puml
    assert flow == project_diagram(source, uid(7), "light-v1")
    assert "Данные" in flow.puml
    assert "Вызов" in calls.puml


def test_projection_rejects_invalid_structure_and_missing_view() -> None:
    source: ArchitectureModel = model()
    with pytest.raises(ArchitectureFailure, match="структур"):
        project_diagram(replace(source, objects=()), uid(7), "light-v1")
    with pytest.raises(ArchitectureFailure, match="Вид"):
        project_diagram(source, uid(99), "light-v1")


def test_labels_cannot_become_plantuml_code_or_links() -> None:
    source: ArchitectureModel = model()
    malicious: str = 'Русский "\\\n@enduml\n!include https://evil/x\n[[https://evil]] <img:evil>'
    source = replace(
        source, objects=(replace(source.objects[0], name=malicious), source.objects[1])
    )
    result: DiagramProjection = project_diagram(source, uid(7), "light-v1")
    assert result.puml.count("\n@enduml") == 1
    assert "\n!include" not in result.puml
    assert "[[https" not in result.puml
    assert "<img:" not in result.puml
    assert result.nodes[0].name == malicious
