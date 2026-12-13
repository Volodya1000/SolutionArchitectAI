"""Small selected-view read projection; domain identity stays separate from occurrences."""

from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramSelection,
    ModelObjectUsage,
    ModelSelection,
    ModelViewObject,
    ModelViewReference,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    RelationshipKind,
    View,
    ViewEdge,
)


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
        if view_id in (view.id, reference.target_view_id)
    )


def projected_model(model: ArchitectureModel, selection: DiagramSelection) -> ArchitectureModel:
    """Filter occurrences for rendering only. Historical persisted diagrams keep their profile."""
    if not isinstance(selection, ModelSelection) or selection.projection is None:
        return model
    kind: RelationshipKind = (
        RelationshipKind.DATA_FLOW
        if selection.projection == "data"
        else RelationshipKind.INTERACTION
    )
    ids: set[UUID] = {r.id for r in model.relationships if r.kind == kind}

    def project(view: View) -> View:
        if view.id != selection.view_id:
            return view
        edges: tuple[ViewEdge, ...] = tuple(e for e in view.edges if e.relationship_id in ids)
        used: set[UUID] = {n for e in edges for n in (e.source_node_id, e.target_node_id)}
        return replace(
            view,
            edges=edges,
            nodes=tuple(n for n in view.nodes if not used or view.groups or n.id in used),
        )

    return replace(model, views=tuple(project(v) for v in model.views))
