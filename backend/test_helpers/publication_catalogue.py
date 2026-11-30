from dataclasses import replace
from uuid import UUID, uuid5

from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
    ViewFolder,
    ViewNode,
)


def publication_catalogue(workspace_id: UUID) -> ArchitectureModel:
    component: ArchitectureObject = ArchitectureObject(
        uuid5(workspace_id, "component"),
        "Shared component",
        ObjectKind.COMPONENT,
        Provenance("manual", "Architect"),
    )
    data: ArchitectureObject = ArchitectureObject(
        uuid5(workspace_id, "data"),
        "Sales data",
        ObjectKind.DATA,
        Provenance("manual", "Architect"),
    )
    relationship: Relationship = Relationship(
        uuid5(workspace_id, "relationship"),
        "Uses data",
        RelationshipKind.ASSOCIATION,
        component.id,
        data.id,
        Provenance("manual", "Architect"),
    )
    folder: ViewFolder = ViewFolder(uuid5(workspace_id, "folder"), "Views")
    node: ViewNode = ViewNode(uuid5(workspace_id, "node"), component.id)
    first: View = View(
        uuid5(workspace_id, "view-1"), "First view", folder.id, "logical", nodes=(node,)
    )
    second: View = View(
        uuid5(workspace_id, "view-2"),
        "Independent view",
        folder.id,
        "logical",
        nodes=(replace(node, id=uuid5(workspace_id, "node-2")),),
    )
    return ArchitectureModel(
        workspace_id,
        "Shared catalogue",
        objects=(component, data),
        relationships=(relationship,),
        folders=(folder,),
        views=(first, second),
        tree_order=(folder.id, first.id, second.id),
    )


def changed_catalogue(model: ArchitectureModel) -> ArchitectureModel:
    component: ArchitectureObject = next(
        item for item in model.objects if item.kind == ObjectKind.COMPONENT
    )
    view: View = model.views[0]
    return replace(
        model,
        objects=tuple(
            replace(item, name="Renamed shared component") if item.id == component.id else item
            for item in model.objects
        ),
        relationships=(replace(model.relationships[0], name="Changed association"),),
        views=(replace(view, nodes=(replace(view.nodes[0], x=42.0),)), *model.views[1:]),
    )
