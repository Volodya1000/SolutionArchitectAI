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

from solution_architect_ai.application.internal.architecture.model_workspace import (
    view_objects,
    view_references,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    ModelObjectUsage,
    ModelViewObject,
    ModelViewReference,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel, ViewReference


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
