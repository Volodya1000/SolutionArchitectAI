from dataclasses import replace
from uuid import UUID, uuid4

from backend.test_helpers.model_workspace import (
    CALL_NODE,
    CALL_VIEW,
    DATA_NODE,
    DATA_VIEW,
    LOADER,
    reporting_workspace,
)
from solution_architect_ai.application.internal.architecture.workspace.model_workspace import (
    view_objects,
    view_references,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DraftDiagramSource,
    ModelObjectUsage,
    ModelViewObject,
    ModelViewReference,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.domain.architecture.model import ArchitectureModel, ViewReference
from solution_architect_ai.infrastructure.rendering.plantuml_projection import project_diagram


def test_reporting_loader_uses_one_domain_id_and_two_distinct_occurrences() -> None:
    model: ArchitectureModel = reporting_workspace(uuid4(), uuid4())
    entry: ModelViewObject = next(
        item for item in view_objects(model, DATA_VIEW) if item.object.id == LOADER
    )
    assert entry.object.name == "Сервис загрузки данных"
    assert entry.object.alias == "загрузчик"
    assert entry.usages == (
        ModelObjectUsage(
            view_id=DATA_VIEW,
            view_name="Потоки данных",
            instance_id=DATA_NODE,
            label="Сервис загрузки данных",
        ),
        ModelObjectUsage(
            view_id=CALL_VIEW,
            view_name="Взаимодействия",
            instance_id=CALL_NODE,
            label="Сервис загрузки данных",
        ),
    )
    assert (
        next(item for item in view_objects(model, CALL_VIEW) if item.object.id == LOADER) == entry
    )


def test_include_is_navigable_in_both_directions_without_flattening_views() -> None:
    model: ArchitectureModel = reporting_workspace(uuid4(), uuid4())
    reference: UUID = uuid4()
    model = replace(
        model,
        views=(
            replace(model.views[0], references=(ViewReference(reference, CALL_VIEW),)),
            model.views[1],
        ),
    )
    assert view_references(model, DATA_VIEW) == (
        ModelViewReference(
            reference_id=reference,
            view_id=CALL_VIEW,
            view_name="Взаимодействия",
            direction="include",
        ),
    )
    assert view_references(model, CALL_VIEW) == (
        ModelViewReference(
            reference_id=reference,
            view_id=DATA_VIEW,
            view_name="Потоки данных",
            direction="included_by",
        ),
    )
    assert len(view_objects(model, DATA_VIEW)) == 11


def test_reporting_reference_moves_opposite_to_the_loader_initiated_call() -> None:
    task_id: UUID = uuid4()
    model: ArchitectureModel = reporting_workspace(uuid4(), task_id)
    identity: DiagramSourceIdentity = DiagramSourceIdentity(
        task_id, DraftDiagramSource(version=1, digest="a" * 64), "Черновик №1", "a" * 64
    )
    data: PlantUMLProjection = project_diagram(model, DATA_VIEW, "light-v1", identity)
    calls: PlantUMLProjection = project_diagram(model, CALL_VIEW, "light-v1", identity)
    accounting: UUID = UUID("53a1efa1-ad5a-5bc3-9388-cef60cf6a8c8")
    assert [
        (edge.source_id, edge.target_id)
        for edge in data.edges
        if edge.entity_id == UUID("ac43febd-a535-5f14-b35e-7a95bcc0a51e")
    ] == [(accounting, LOADER)]
    assert [
        (edge.source_id, edge.target_id)
        for edge in calls.edges
        if edge.entity_id == UUID("a627a50f-4104-5e7f-88ec-b83413bfc68a")
    ] == [(LOADER, accounting)]
