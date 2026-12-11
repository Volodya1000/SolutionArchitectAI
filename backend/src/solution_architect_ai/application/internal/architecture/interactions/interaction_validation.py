from uuid import UUID

from solution_architect_ai.application.internal.architecture.design.design_evidence import (
    validate_citations,
)
from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
    OperationReferenceRegistry,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignInteractionProposal,
    InteractionOperation,
    InterfaceOperation,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)


def validate_interaction_operations(
    result: DesignInteractionProposal, references: DesignReferenceResolver
) -> None:
    context: DesignContext = references.context
    references_seen: OperationReferenceRegistry = OperationReferenceRegistry()
    interfaces: dict[str, InterfaceOperation] = {
        item.local_key: item for item in result.operations if isinstance(item, InterfaceOperation)
    }
    flow_refs: set[str] = set()
    for operation in result.operations:
        references_seen.claim_reference(operation.local_key, operation.existing_ref)
        validate_citations(operation.evidence, references, "operations.evidence")
        if isinstance(operation, InterfaceOperation):
            _validate_interface_operation(operation, references)
        else:
            _validate_interaction(operation, references, interfaces, flow_refs)
    if context.interaction_subject_id is not None and not any(
        references.resolve_alias(ref).ref.id == context.interaction_subject_id
        for ref in references_seen.existing_refs
    ):
        raise EvidenceValidationFailure(
            "operations.existing_ref", "selected_interaction_subject_not_updated"
        )


def _validate_interface_operation(
    operation: InterfaceOperation, references: DesignReferenceResolver
) -> None:
    references.active_object(operation.owner_ref, "operations.owner_ref")
    if operation.existing_ref is not None:
        references.resolve_object(operation.existing_ref, object_kind=ObjectKind.INTERFACE)


def _validate_interaction(
    operation: InteractionOperation,
    references: DesignReferenceResolver,
    interfaces: dict[str, InterfaceOperation],
    flow_refs: set[str],
) -> None:
    initiator: ArchitectureObject = references.active_object(
        operation.initiator_ref, "operations.initiator_ref"
    )
    receiver: ArchitectureObject = references.active_object(
        operation.receiver_ref, "operations.receiver_ref"
    )
    if operation.initiator_ref == operation.receiver_ref:
        raise EvidenceValidationFailure("operations.receiver_ref", "same_interaction_endpoints")
    previous: Relationship | None = (
        references.resolve_interaction(operation.existing_ref) if operation.existing_ref else None
    )
    local: InterfaceOperation | None = interfaces.get(operation.interface_ref)
    owner: ArchitectureObject | None = references.resolve_object(local.owner_ref) if local else None
    if local is None:
        interface: ArchitectureObject = references.resolve_object(
            operation.interface_ref, object_kind=ObjectKind.INTERFACE
        )
        owner_id: UUID | None = interface.owner_id
    else:
        owner_id = owner.id if owner else None
    if owner_id != receiver.id:
        raise EvidenceValidationFailure(
            "operations.interface_ref", "interface_owner_must_be_call_receiver"
        )
    _validate_call_flow_links(references, operation, previous, initiator.id, receiver.id, flow_refs)


def _validate_call_flow_links(
    references: DesignReferenceResolver,
    operation: InteractionOperation,
    previous: Relationship | None,
    initiator_id: UUID,
    receiver_id: UUID,
    flow_refs: set[str],
) -> None:
    if len(set(operation.flow_refs)) != len(operation.flow_refs) or flow_refs.intersection(
        operation.flow_refs
    ):
        raise EvidenceValidationFailure("operations.flow_refs", "duplicate_flow_link")
    flow_refs.update(operation.flow_refs)
    unchanged_ends: bool = previous is not None and (previous.source_id, previous.target_id) == (
        initiator_id,
        receiver_id,
    )
    endpoints: set[UUID] = {initiator_id, receiver_id}
    if not unchanged_ends:
        _validate_retained_flow_pairs(references, previous, endpoints)
    for ref in operation.flow_refs:
        _validate_new_flow_ref(references, ref, previous, unchanged_ends, endpoints)


def _validate_retained_flow_pairs(
    references: DesignReferenceResolver, previous: Relationship | None, endpoints: set[UUID]
) -> None:
    context: DesignContext = references.context
    if previous is None:
        return
    linked: tuple[Relationship, ...] = tuple(
        flow
        for flow in context.model.relationships
        if flow.kind == RelationshipKind.DATA_FLOW and flow.semantics.interaction_id == previous.id
    )
    for flow in linked:
        if {flow.source_id, flow.target_id} != endpoints:
            raise EvidenceValidationFailure(
                "operations.receiver_ref", "retained_flow_endpoints_do_not_match_call"
            )


def _validate_new_flow_ref(
    references: DesignReferenceResolver,
    ref: str,
    previous: Relationship | None,
    unchanged_ends: bool,
    endpoints: set[UUID],
) -> None:
    flow: Relationship = references.resolve_flow(ref)
    retained: bool = (
        unchanged_ends and previous is not None and flow.semantics.interaction_id == previous.id
    )
    if not retained and {flow.source_id, flow.target_id} != endpoints:
        raise EvidenceValidationFailure("operations.flow_refs", "flow_endpoints_do_not_match_call")
    if flow.semantics.interaction_id is not None and (
        previous is None or flow.semantics.interaction_id != previous.id
    ):
        raise EvidenceValidationFailure("operations.flow_refs", "flow_linked_to_other_interaction")
