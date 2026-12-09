"""Small selected-view read projection; domain identity stays separate from occurrences."""

from uuid import UUID

from solution_architect_ai.application.models.inbound.diagram_models import (
    ModelObjectUsage,
    ModelViewObject,
    ModelViewReference,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View


def view_objects(model: ArchitectureModel, view_id: UUID) -> tuple[ModelViewObject, ...]:
    selected: View = next(view for view in model.views if view.id == view_id)
    object_ids: set[UUID] = {node.object_id for node in selected.nodes}
    return tuple(
        ModelViewObject(
            object=item,
            usages=tuple(
                ModelObjectUsage(
                    view_id=view.id,
                    view_name=view.name,
                    instance_id=node.id,
                    label=node.label_override if node.label_override is not None else item.name,
                )
                for view in model.views
                for node in view.nodes
                if node.object_id == item.id
            ),
        )
        for item in model.objects
        if item.id in object_ids
    )


def view_references(model: ArchitectureModel, view_id: UUID) -> tuple[ModelViewReference, ...]:
    names: dict[UUID, str] = {view.id: view.name for view in model.views}
    return tuple(
        ModelViewReference(
            reference_id=reference.id,
            view_id=reference.target_view_id if view.id == view_id else view.id,
            view_name=names[reference.target_view_id if view.id == view_id else view.id],
            direction="include" if view.id == view_id else "included_by",
        )
        for view in model.views
        for reference in view.references
        if view.id == view_id or reference.target_view_id == view_id
    )
