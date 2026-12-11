"""Keep catalogued identity and relationship roles separate from deployment location."""

from uuid import UUID

from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchGraph,
    SketchNode,
    SketchSource,
)
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
    RelationshipKind,
)


def validate_catalog_roles(graph: SketchGraph, model: ArchitectureModel) -> None:
    sources: dict[str, SketchSource] = {source.ref: source for source in graph.sources}
    nodes: dict[str, SketchNode] = {node.id: node for node in graph.nodes}
    relationships: dict[UUID, Relationship] = {
        relationship.id: relationship for relationship in model.relationships
    }
    node: SketchNode
    index: int
    for index, node in enumerate(graph.nodes):
        _validate_named_identity(node, model.objects, index)
    edge: SketchEdge
    for index, edge in enumerate(graph.edges):
        relationship: Relationship
        for relationship in _cited_relationships(edge, sources, relationships):
            if _same_relationship_kind(edge, relationship):
                _validate_relationship_roles(edge, nodes, relationship, index)


def _cited_relationships(
    edge: SketchEdge,
    sources: dict[str, SketchSource],
    relationships: dict[UUID, Relationship],
) -> tuple[Relationship, ...]:
    subjects: tuple[SubjectRef | None, ...] = tuple(
        sources[citation.ref].subject for citation in edge.evidence
    )
    return tuple(
        relationships[subject.id]
        for subject in subjects
        if subject is not None
        and subject.kind == SubjectKind.RELATIONSHIP
        and subject.id in relationships
    )


def _validate_named_identity(
    node: SketchNode, objects: tuple[ArchitectureObject, ...], index: int
) -> None:
    label: str = node.label.strip().casefold()
    matches: tuple[ArchitectureObject, ...] = tuple(
        record
        for record in objects
        if label in {record.name.strip().casefold(), (record.alias or "").strip().casefold()}
    )
    if matches and not any(
        node.existing_object_id == record.id and node.kind.value == record.kind.value
        for record in matches
    ):
        raise EvidenceValidationFailure(
            f"nodes.{index}.existing_object_id", "catalog_participant_requires_matching_identity"
        )


def _same_relationship_kind(edge: SketchEdge, relationship: Relationship) -> bool:
    expected: RelationshipKind = (
        RelationshipKind.INTERACTION
        if edge.kind == SketchEdgeKind.CALL
        else RelationshipKind.DATA_FLOW
    )
    return relationship.kind == expected


def _validate_relationship_roles(
    edge: SketchEdge,
    nodes: dict[str, SketchNode],
    relationship: Relationship,
    index: int,
) -> None:
    # Call initiation and data movement can differ. Only the same relationship kind
    # establishes endpoint roles; a deployment association establishes neither.
    # A relationship citation claims this existing route. Alternatives remain possible
    # using independent source/object evidence rather than the old route as their basis.
    if nodes[edge.source].existing_object_id != relationship.source_id:
        raise EvidenceValidationFailure(
            f"edges.{index}.source", "catalog_relationship_source_mismatch"
        )
    targets: set[UUID] = {relationship.target_id}
    if edge.kind == SketchEdgeKind.CALL and relationship.semantics.interface_id is not None:
        targets.add(relationship.semantics.interface_id)
    if nodes[edge.target].existing_object_id not in targets:
        raise EvidenceValidationFailure(
            f"edges.{index}.target", "catalog_relationship_target_mismatch"
        )
