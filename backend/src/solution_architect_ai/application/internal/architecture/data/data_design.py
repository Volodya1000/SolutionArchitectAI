"""Bounded data operations over the shared architecture catalogue and view relations."""

from dataclasses import replace
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    merged_attributes,
)
from solution_architect_ai.application.internal.architecture.design.design_provenance import (
    cited_provenance,
)
from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.architecture.publication.applicability_review import (
    review_subjects_check,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DataFlowOperation,
    DataSetOperation,
    DesignDataProposal,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignBinding
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.commands import PutObject, PutRelationship, PutView
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
    ViewEdge,
    ViewNode,
)
from solution_architect_ai.domain.architecture.operations import (
    apply_command,
    architecture_identifiers,
    insert_decision,
)


def _data_provenance(context: DesignContext, result: DesignDataProposal) -> Provenance:
    cited: set[str] = {
        citation.ref
        for citation in (
            *result.rationale.evidence,
            *result.alternative.evidence,
            *(citation for operation in result.operations for citation in operation.evidence),
        )
    }
    return cited_provenance(context, result.rationale.statement, cited)


def allocated_id(context: DesignContext, proposal_id: UUID, kind: str, key: str) -> UUID:
    identifier: UUID = uuid5(proposal_id, f"{kind}/v1/{key}")
    if identifier in architecture_identifiers(context.model):
        raise EvidenceValidationFailure("operations.local_key", "generated_identifier_conflict")
    return identifier


def _data_set(
    context: DesignContext, operation: DataSetOperation, proposal_id: UUID, provenance: Provenance
) -> ArchitectureObject:
    previous: ArchitectureObject | None = (
        DesignReferenceResolver(context).resolve_object(operation.existing_ref)
        if operation.existing_ref is not None
        else None
    )
    value: ArchitectureObject = previous or ArchitectureObject(
        allocated_id(context, proposal_id, "data-set", operation.local_key),
        operation.name,
        ObjectKind.DATA,
        provenance,
    )
    attributes: tuple[Attribute, ...] = merged_attributes(
        value.attributes,
        {
            "periodicity": operation.periodicity,
            "storage_description": "Не сохраняется" if operation.storage_ref is None else None,
            **{
                key: value
                for key, value in {
                    "readiness": operation.readiness,
                    "classification": operation.classification,
                    "retention_period": operation.retention_period,
                }.items()
                if value is not None or key in operation.clear_fields
            },
        },
    )
    return replace(
        value,
        name=operation.name,
        owner_id=DesignReferenceResolver(context).resolve_object(operation.owner_ref).id,
        storage_id=DesignReferenceResolver(context).resolve_object(operation.storage_ref).id
        if operation.storage_ref is not None
        else None,
        attributes=attributes,
        revision=value.revision + 1 if previous is not None else 1,
    )


def _data_flow(
    context: DesignContext,
    operation: DataFlowOperation,
    proposal_id: UUID,
    provenance: Provenance,
    data_ids: dict[str, UUID],
) -> Relationship:
    previous: Relationship | None = (
        DesignReferenceResolver(context).resolve_flow(operation.existing_ref)
        if operation.existing_ref is not None
        else None
    )
    value: Relationship = previous or Relationship(
        allocated_id(context, proposal_id, "data-flow", operation.local_key),
        operation.name,
        RelationshipKind.DATA_FLOW,
        DesignReferenceResolver(context).resolve_object(operation.source_ref).id,
        DesignReferenceResolver(context).resolve_object(operation.target_ref).id,
        provenance,
    )
    ids: tuple[UUID, ...] = tuple(
        data_ids[ref]
        if ref in data_ids
        else DesignReferenceResolver(context).resolve_object(ref).id
        for ref in operation.data_refs
    )
    return replace(
        value,
        name=operation.name,
        source_id=DesignReferenceResolver(context).resolve_object(operation.source_ref).id,
        target_id=DesignReferenceResolver(context).resolve_object(operation.target_ref).id,
        semantics=replace(
            value.semantics, data_ids=ids, access_mode=AccessMode(operation.access_mode)
        ),
        attributes=merged_attributes(
            value.attributes,
            {
                "periodicity": operation.periodicity,
                **{
                    key: value
                    for key, value in {
                        "transfer_window": operation.transfer_window,
                        "readiness": operation.readiness,
                    }.items()
                    if value is not None or key in operation.clear_fields
                },
            },
        ),
        revision=value.revision + 1 if previous is not None else 1,
    )


def _flow_nodes(
    model: ArchitectureModel, view: View, flow: Relationship, proposal_id: UUID
) -> tuple[ViewNode, ...]:
    nodes: list[ViewNode] = list(view.nodes)
    endpoint: UUID
    for endpoint in (flow.source_id, flow.target_id):
        if not any(node.object_id == endpoint for node in nodes):
            identifier: UUID = uuid5(proposal_id, f"data-node/v1/{view.id}/{endpoint}")
            if identifier in architecture_identifiers(model):
                raise EvidenceValidationFailure("view.nodes", "generated_identifier_conflict")
            nodes.append(ViewNode(identifier, endpoint))
    return tuple(nodes)


def _updated_edge(edge: ViewEdge, flow: Relationship, nodes: tuple[ViewNode, ...]) -> ViewEdge:
    objects: dict[UUID, UUID] = {node.id: node.object_id for node in nodes}
    source: ViewNode = next(node for node in nodes if node.object_id == flow.source_id)
    target: ViewNode = next(node for node in nodes if node.object_id == flow.target_id)
    return replace(
        edge,
        source_node_id=edge.source_node_id
        if objects[edge.source_node_id] == flow.source_id
        else source.id,
        target_node_id=edge.target_node_id
        if objects[edge.target_node_id] == flow.target_id
        else target.id,
        access_mode=flow.semantics.access_mode,
    )


def _flow_view(
    model: ArchitectureModel, view_id: UUID, flow: Relationship, proposal_id: UUID
) -> ArchitectureModel:
    view: View = next(item for item in model.views if item.id == view_id)
    nodes: tuple[ViewNode, ...] = _flow_nodes(model, view, flow, proposal_id)
    edges: tuple[ViewEdge, ...] = tuple(
        _updated_edge(edge, flow, nodes) if edge.relationship_id == flow.id else edge
        for edge in view.edges
    )
    if not any(edge.relationship_id == flow.id for edge in edges):
        edge_id: UUID = uuid5(proposal_id, f"data-edge/v1/{view_id}/{flow.id}")
        if edge_id in architecture_identifiers(model):
            raise EvidenceValidationFailure("view.edges", "generated_identifier_conflict")
        source: ViewNode = next(node for node in nodes if node.object_id == flow.source_id)
        target: ViewNode = next(node for node in nodes if node.object_id == flow.target_id)
        edges = (
            *edges,
            ViewEdge(
                edge_id, flow.id, source.id, target.id, access_mode=flow.semantics.access_mode
            ),
        )
    return apply_command(model, PutView(replace(view, nodes=nodes, edges=edges)))


def put_flow_in_views(
    model: ArchitectureModel, flow: Relationship, selected_view: UUID, proposal_id: UUID
) -> ArchitectureModel:
    model = apply_command(model, PutRelationship(flow))
    view_ids: set[UUID] = {
        view.id
        for view in model.views
        if any(edge.relationship_id == flow.id for edge in view.edges)
    } | {selected_view}
    view_id: UUID
    for view_id in sorted(view_ids, key=str):
        model = _flow_view(model, view_id, flow, proposal_id)
    return model


def data_candidate(
    context: DesignContext,
    result: DesignDataProposal,
    proposal_id: UUID,
    applicability: ApplicabilityReview | None = None,
) -> tuple[ArchitectureModel, tuple[DesignBinding, ...]]:
    model: ArchitectureModel = context.model
    provenance: Provenance = _data_provenance(context, result)
    bindings: dict[str, UUID] = {}
    subjects: list[SubjectRef] = []
    operation: DataSetOperation | DataFlowOperation
    for operation in result.operations:
        if isinstance(operation, DataSetOperation):
            value: ArchitectureObject = _data_set(context, operation, proposal_id, provenance)
            model = apply_command(model, PutObject(value))
            bindings[operation.local_key] = value.id
            subjects.append(SubjectRef(SubjectKind.OBJECT, value.id, value.revision))
    for operation in result.operations:
        if isinstance(operation, DataFlowOperation):
            flow: Relationship = _data_flow(context, operation, proposal_id, provenance, bindings)
            model = put_flow_in_views(model, flow, context.view_id, proposal_id)
            bindings[operation.local_key] = flow.id
            subjects.append(SubjectRef(SubjectKind.RELATIONSHIP, flow.id, flow.revision))
    if applicability is not None:
        if applicability.id in architecture_identifiers(model):
            raise EvidenceValidationFailure("applicability", "generated_identifier_conflict")
        model = replace(
            model,
            checks=(*model.checks, review_subjects_check(context, tuple(subjects), applicability)),
        )
        provenance = replace(
            provenance,
            subject_refs=(
                *provenance.subject_refs,
                SubjectRef(SubjectKind.CHECK, applicability.id),
            ),
        )
    decision: Decision = Decision(
        allocated_id(context, proposal_id, "data-decision", "review"),
        result.rationale.statement,
        f"{result.alternative.description}\n{result.alternative.consequences}\n{result.alternative.boundaries}",
        provenance,
        status=DecisionStatus.ACCEPTED,
        requirement_refs=provenance.requirement_refs,
        rule_refs=provenance.rule_refs,
        subject_refs=tuple(subjects),
    )
    return insert_decision(model, decision), tuple(
        DesignBinding(key, value) for key, value in bindings.items()
    )
