from dataclasses import dataclass, replace
from uuid import UUID

from solution_architect_ai.domain.architecture.commands import (
    ArchitectureCommand,
    MoveViewNode,
    PutFolder,
    PutObject,
    PutRelationship,
    PutView,
    RemoveObject,
    RemoveView,
    RenameObject,
    SetRelationshipTarget,
)
from solution_architect_ai.domain.architecture.model import (
    Approval,
    ArchitectureModel,
    ArchitectureObject,
    Quality,
    Relationship,
    View,
    ViewFolder,
    ViewNode,
)
from solution_architect_ai.domain.architecture.validation import Identified


class ArchitectureCommandError(ValueError):
    pass


def replace_record[RecordT: Identified](
    records: tuple[RecordT, ...], value: RecordT
) -> tuple[RecordT, ...]:
    if any(item.id == value.id for item in records):
        return tuple(value if item.id == value.id else item for item in records)
    return (*records, value)


def find_record[RecordT: Identified](records: tuple[RecordT, ...], identifier: UUID) -> RecordT:
    result: RecordT | None = next((item for item in records if item.id == identifier), None)
    if result is None:
        raise ArchitectureCommandError(f"ID {identifier} does not exist")
    return result


def apply_command(model: ArchitectureModel, command: ArchitectureCommand) -> ArchitectureModel:
    if isinstance(command, RenameObject | MoveViewNode | SetRelationshipTarget):
        return edit_existing(model, command)
    return edit_catalogue(model, command)


def edit_existing(
    model: ArchitectureModel, command: RenameObject | MoveViewNode | SetRelationshipTarget
) -> ArchitectureModel:
    match command:
        case RenameObject():
            architecture_object: ArchitectureObject = find_record(model.objects, command.object_id)
            changed_object: ArchitectureObject = replace(
                architecture_object, name=command.name, quality=Quality(), approval=Approval()
            )
            return replace(model, objects=replace_record(model.objects, changed_object))
        case MoveViewNode():
            view: View = find_record(model.views, command.view_id)
            node: ViewNode = find_record(view.nodes, command.node_id)
            changed_view: View = replace(
                view, nodes=replace_record(view.nodes, replace(node, x=command.x, y=command.y))
            )
            return replace(model, views=replace_record(model.views, changed_view))
        case SetRelationshipTarget():
            relationship: Relationship = find_record(model.relationships, command.relationship_id)
            return replace(
                model,
                relationships=replace_record(
                    model.relationships,
                    replace(
                        relationship,
                        target_id=command.target_id,
                        quality=Quality(),
                        approval=Approval(),
                    ),
                ),
            )


def edit_catalogue(
    model: ArchitectureModel,
    command: PutObject | PutRelationship | PutView | PutFolder | RemoveObject | RemoveView,
) -> ArchitectureModel:
    match command:
        case PutObject(architecture_object):
            return put_object(model, architecture_object)
        case PutRelationship(relationship):
            return put_relationship(model, relationship)
        case PutView(view):
            return replace(
                model,
                views=replace_record(model.views, view),
                tree_order=append_tree_id(model, view),
            )
        case PutFolder(folder):
            return replace(
                model,
                folders=replace_record(model.folders, folder),
                tree_order=append_tree_id(model, folder),
            )
        case RemoveObject(object_id):
            return remove_object(model, object_id)
        case RemoveView(view_id):
            return remove_view(model, view_id)


def put_object(model: ArchitectureModel, value: ArchitectureObject) -> ArchitectureModel:
    previous: ArchitectureObject | None = next(
        (item for item in model.objects if item.id == value.id), None
    )
    if previous is not None:
        value = replace(
            value, provenance=previous.provenance, approval=Approval(), quality=Quality()
        )
        if (previous.kind, previous.attributes, previous.owner_id, previous.storage_id) != (
            value.kind,
            value.attributes,
            value.owner_id,
            value.storage_id,
        ):
            model = invalidate_object_dependents(model, value.id)
    value = replace(value, approval=Approval(), quality=Quality())
    return replace(model, objects=replace_record(model.objects, value))


def append_tree_id(model: ArchitectureModel, value: View | ViewFolder) -> tuple[UUID, ...]:
    return model.tree_order if value.id in model.tree_order else (*model.tree_order, value.id)


def invalidate_object_dependents(model: ArchitectureModel, object_id: UUID) -> ArchitectureModel:
    affected: set[UUID] = {object_id} | {
        item.id for item in model.objects if object_id in (item.owner_id, item.storage_id)
    }
    return replace(
        model,
        objects=tuple(
            replace(item, quality=Quality(), approval=Approval()) if item.id in affected else item
            for item in model.objects
        ),
        relationships=tuple(
            replace(item, quality=Quality(), approval=Approval())
            if affected.intersection(
                (
                    item.source_id,
                    item.target_id,
                    item.semantics.interface_id,
                    *item.semantics.data_ids,
                )
            )
            else item
            for item in model.relationships
        ),
    )


def put_relationship(model: ArchitectureModel, value: Relationship) -> ArchitectureModel:
    previous: Relationship | None = next(
        (item for item in model.relationships if item.id == value.id), None
    )
    if previous is not None:
        value = replace(
            value, provenance=previous.provenance, approval=Approval(), quality=Quality()
        )
    value = replace(value, approval=Approval(), quality=Quality())
    return replace(model, relationships=replace_record(model.relationships, value))


def object_usages(model: ArchitectureModel, object_id: UUID) -> tuple[UUID, ...]:
    relations: set[UUID] = {
        item.id
        for item in model.relationships
        if object_id
        in (item.source_id, item.target_id, item.semantics.interface_id, *item.semantics.data_ids)
    }
    views: set[UUID] = {
        view.id
        for view in model.views
        if any(node.object_id == object_id for node in view.nodes)
        or any(group.object_id == object_id for group in view.groups)
    }
    owners: set[UUID] = {
        item.id for item in model.objects if object_id in (item.owner_id, item.storage_id)
    }
    return tuple(sorted(relations | views | owners, key=str))


def remove_object(model: ArchitectureModel, object_id: UUID) -> ArchitectureModel:
    find_record(model.objects, object_id)
    usages: tuple[UUID, ...] = object_usages(model, object_id)
    if usages:
        raise ArchitectureCommandError(f"Object is used by: {', '.join(map(str, usages))}")
    return replace(
        model,
        objects=tuple(item for item in model.objects if item.id != object_id),
        selected_object_ids=tuple(item for item in model.selected_object_ids if item != object_id),
    )


def remove_view(model: ArchitectureModel, view_id: UUID) -> ArchitectureModel:
    find_record(model.views, view_id)
    usages: tuple[UUID, ...] = tuple(
        view.id
        for view in model.views
        if any(reference.target_view_id == view_id for reference in view.references)
    )
    if usages:
        raise ArchitectureCommandError(f"View is included by: {', '.join(map(str, usages))}")
    return replace(
        model,
        views=tuple(view for view in model.views if view.id != view_id),
        tree_order=tuple(item for item in model.tree_order if item != view_id),
    )


@dataclass(frozen=True)
class ProjectedNode:
    id: UUID
    object_id: UUID
    name: str
    label: str
    has_label_override: bool
    x: float
    y: float


def project_view(model: ArchitectureModel, view_id: UUID) -> tuple[ProjectedNode, ...]:
    view: View = find_record(model.views, view_id)
    names: dict[UUID, str] = {item.id: item.name for item in model.objects}
    return tuple(
        ProjectedNode(
            node.id,
            node.object_id,
            names.get(node.object_id, "[missing object]"),
            node.label_override
            if node.label_override is not None
            else names.get(node.object_id, "[missing object]"),
            node.label_override is not None,
            node.x,
            node.y,
        )
        for node in view.nodes
    )
