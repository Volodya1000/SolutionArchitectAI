from collections.abc import Iterable
from math import isfinite
from typing import Protocol
from uuid import UUID

from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    ObjectKind,
    Provenance,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
    Source,
    SourcePin,
    View,
    ViewEdge,
    ViewFolder,
    ViewGroup,
    ViewNode,
    ViewReference,
)
from solution_architect_ai.domain.architecture.validation_v11 import validate_v11


class Identified(Protocol):
    @property
    def id(self) -> UUID: ...


class StructureValidator:
    def __init__(self, model: ArchitectureModel) -> None:
        self.model: ArchitectureModel = model
        self.issues: list[ValidationIssue] = []
        self.seen: set[UUID] = set()
        self.objects: dict[UUID, ObjectKind] = {item.id: item.kind for item in model.objects}

    def issue(self, entity_id: UUID | None, field: str, code: str, message: str) -> None:
        self.issues.append(ValidationIssue(code, entity_id, field, message))

    def required(self, entity_id: UUID | None, field: str, value: str) -> None:
        if not value.strip():
            self.issue(entity_id, field, "required_field", "A non-empty value is required")

    def unique(self, records: Iterable[Identified]) -> None:
        record: Identified
        for record in records:
            if record.id in self.seen:
                self.issue(record.id, "id", "duplicate_id", "ID is already used in this model")
            self.seen.add(record.id)

    def reference(
        self, entity_id: UUID | None, field: str, target: UUID | None, available: Iterable[UUID]
    ) -> None:
        if target is not None and target not in available:
            self.issue(
                entity_id, field, "missing_reference", f"Referenced ID {target} does not exist"
            )

    def provenance(self, entity_id: UUID, provenance: Provenance) -> None:
        self.required(entity_id, "provenance.kind", provenance.kind)
        self.required(entity_id, "provenance.author", provenance.author)
        source_id: UUID
        for source_id in provenance.source_ids:
            self.reference(
                entity_id, "provenance.source_ids", source_id, {s.id for s in self.model.sources}
            )

    def catalogue(self) -> None:
        self.required(None, "name", self.model.name)
        collection: tuple[Identified, ...]
        for collection in (
            self.model.objects,
            self.model.relationships,
            self.model.sources,
            self.model.decisions,
            self.model.folders,
            self.model.views,
        ):
            self.unique(collection)
        self.catalogue_objects()
        self.sources()
        self.decisions()
        selected_id: UUID
        for selected_id in self.model.selected_object_ids:
            self.reference(None, "selected_object_ids", selected_id, self.objects)

    def catalogue_objects(self) -> None:
        item: ArchitectureObject
        for item in self.model.objects:
            self.required(item.id, "name", item.name)
            self.provenance(item.id, item.provenance)
            self.reference(item.id, "owner_id", item.owner_id, self.objects)
            self.reference(item.id, "storage_id", item.storage_id, self.objects)
            if item.kind == ObjectKind.INTERFACE and item.owner_id is None:
                self.issue(item.id, "owner_id", "required_field", "An interface needs an owner")
            if item.owner_id is not None and self.objects.get(item.owner_id) in {
                ObjectKind.DATA,
                ObjectKind.INTERFACE,
            }:
                self.issue(
                    item.id,
                    "owner_id",
                    "invalid_endpoint_type",
                    "An interface owner must be an active object",
                )

    def sources(self) -> None:
        source: Source | SourcePin
        for source in self.model.sources:
            field: str
            value: str
            for field, value in (
                ("document_id", str(source.document_id)),
                ("version_id", str(source.version_id)),
            ):
                self.required(source.id, field, value)
            if isinstance(source, Source):
                self.required(source.id, "path", source.path)
                self.required(source.id, "section", source.section)
            if len(source.sha256) != 64 or any(c not in "0123456789abcdef" for c in source.sha256):
                self.issue(source.id, "sha256", "invalid_digest", "Expected a SHA-256 hex digest")

    def decisions(self) -> None:
        decision: Decision
        for decision in self.model.decisions:
            self.required(decision.id, "proposal", decision.proposal)
            self.required(decision.id, "alternative", decision.alternative)
            self.provenance(decision.id, decision.provenance)

    def relationships(self) -> None:
        relation: Relationship
        for relation in self.model.relationships:
            self.required(relation.id, "name", relation.name)
            self.provenance(relation.id, relation.provenance)
            self.reference(relation.id, "source_id", relation.source_id, self.objects)
            self.reference(relation.id, "target_id", relation.target_id, self.objects)
            self.relationship_semantics(relation)

    def relationship_semantics(self, relation: Relationship) -> None:
        semantics: RelationshipSemantics = relation.semantics
        data_id: UUID
        for data_id in semantics.data_ids:
            self.reference(relation.id, "semantics.data_ids", data_id, self.objects)
            if data_id in self.objects and self.objects[data_id] != ObjectKind.DATA:
                self.issue(
                    relation.id,
                    "semantics.data_ids",
                    "invalid_endpoint_type",
                    "Expected a data object",
                )
        self.reference(relation.id, "semantics.interface_id", semantics.interface_id, self.objects)
        interactions: set[UUID] = {
            r.id for r in self.model.relationships if r.kind == RelationshipKind.INTERACTION
        }
        self.reference(
            relation.id, "semantics.interaction_id", semantics.interaction_id, interactions
        )
        if semantics.interface_id is not None and semantics.interface_id in self.objects:
            interface: ArchitectureObject = next(
                item for item in self.model.objects if item.id == semantics.interface_id
            )
            if interface.kind != ObjectKind.INTERFACE or interface.owner_id != relation.target_id:
                self.issue(
                    relation.id,
                    "semantics.interface_id",
                    "invalid_endpoint_type",
                    "Expected an interface owned by the target object",
                )

    def tree(self) -> None:
        parents: dict[UUID, UUID | None] = {
            folder.id: folder.parent_id for folder in self.model.folders
        }
        folder: ViewFolder
        for folder in self.model.folders:
            self.required(folder.id, "name", folder.name)
            self.reference(folder.id, "parent_id", folder.parent_id, parents)
            self.folder_cycle(folder, parents)
        tree_ids: set[UUID] = set(parents) | {view.id for view in self.model.views}
        if set(self.model.tree_order) != tree_ids:
            self.issue(
                None,
                "tree_order",
                "incomplete_tree",
                "Tree ordering must contain every folder and view exactly once",
            )
        if len(set(self.model.tree_order)) != len(self.model.tree_order):
            self.issue(None, "tree_order", "duplicate_id", "Tree ordering repeats an ID")
        item_id: UUID
        for item_id in self.model.tree_order:
            self.reference(None, "tree_order", item_id, tree_ids)

    def folder_cycle(self, folder: ViewFolder, parents: dict[UUID, UUID | None]) -> None:
        visited: set[UUID] = {folder.id}
        current: UUID | None = folder.parent_id
        while current is not None and current in parents:
            if current in visited:
                self.issue(
                    folder.id, "parent_id", "folder_cycle", "Folder parent chain contains a cycle"
                )
                return
            visited.add(current)
            current = parents[current]

    def views(self) -> None:
        view: View
        for view in self.model.views:
            self.required(view.id, "name", view.name)
            self.required(view.id, "viewpoint", view.viewpoint)
            self.reference(view.id, "folder_id", view.folder_id, {f.id for f in self.model.folders})
            records: tuple[Identified, ...]
            for records in (view.nodes, view.edges, view.references, view.groups):
                self.unique(records)
            if not isfinite(view.scale) or view.scale <= 0:
                self.issue(view.id, "scale", "invalid_layout", "Scale must be positive and finite")
            if not isfinite(view.renderer.scale) or view.renderer.scale <= 0:
                self.issue(
                    view.id, "renderer.scale", "invalid_layout", "Scale must be positive and finite"
                )
            self.view_nodes(view)
            self.edges(view)

    def view_nodes(self, view: View) -> None:
        node: ViewNode
        for node in view.nodes:
            self.reference(node.id, "object_id", node.object_id, self.objects)
            self.position(node.id, node.x, node.y)
        reference: ViewReference
        for reference in view.references:
            if reference.target_view_id == view.id:
                self.issue(
                    reference.id,
                    "target_view_id",
                    "self_include",
                    "Include must refer to another view",
                )
            self.reference(
                reference.id,
                "target_view_id",
                reference.target_view_id,
                {v.id for v in self.model.views},
            )
            self.position(reference.id, reference.x, reference.y)
        group: ViewGroup
        for group in view.groups:
            self.reference(group.id, "object_id", group.object_id, self.objects)
            node_id: UUID
            for node_id in group.node_ids:
                self.reference(group.id, "node_ids", node_id, {n.id for n in view.nodes})

    def position(self, entity_id: UUID, x: float, y: float) -> None:
        if not isfinite(x) or not isfinite(y):
            self.issue(entity_id, "position", "invalid_layout", "Coordinates must be finite")

    def edges(self, view: View) -> None:
        nodes: dict[UUID, UUID] = {node.id: node.object_id for node in view.nodes}
        relations: dict[UUID, Relationship] = {r.id: r for r in self.model.relationships}
        edge: ViewEdge
        for edge in view.edges:
            self.reference(edge.id, "relationship_id", edge.relationship_id, relations)
            self.reference(edge.id, "source_node_id", edge.source_node_id, nodes)
            self.reference(edge.id, "target_node_id", edge.target_node_id, nodes)
            relation: Relationship | None = relations.get(edge.relationship_id)
            self.edge_endpoints(edge, nodes, relation)
            x: float
            y: float
            for x, y in edge.points:
                self.position(edge.id, x, y)

    def edge_endpoints(
        self, edge: ViewEdge, nodes: dict[UUID, UUID], relation: Relationship | None
    ) -> None:
        if relation is None:
            return
        field: str
        node_id: UUID
        endpoint: UUID
        for field, node_id, endpoint in (
            ("source_node_id", edge.source_node_id, relation.source_id),
            ("target_node_id", edge.target_node_id, relation.target_id),
        ):
            if node_id in nodes and nodes[node_id] != endpoint:
                self.issue(
                    edge.id,
                    field,
                    "endpoint_mismatch",
                    "Visual endpoint disagrees with the shared relationship",
                )


def validate_model(model: ArchitectureModel) -> ValidationResult:
    validator: StructureValidator = StructureValidator(model)
    validator.catalogue()
    validator.relationships()
    validator.tree()
    validator.views()
    return ValidationResult((*validator.issues, *validate_v11(model)))
