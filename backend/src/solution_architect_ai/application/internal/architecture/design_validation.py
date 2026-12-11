from uuid import UUID

from solution_architect_ai.application.internal.architecture.design_rules import (
    validate_role_assignment,
)
from solution_architect_ai.application.internal.architecture.interaction_exceptions import (
    validate_exception_uses,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    ComponentDesignResponse,
    CreateInternalComponent,
    DataDesignResponse,
    DataFlowOperation,
    DataSetOperation,
    DesignCitation,
    DesignDataProposal,
    DesignInteractionProposal,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    InteractionDesignResponse,
    InteractionOperation,
    InterfaceOperation,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Relationship,
    RelationshipKind,
)


def resolve_alias(
    context: DesignContext, alias: str, kind: SubjectKind | None = None
) -> DesignAlias:
    value: DesignAlias | None = next(
        (item for item in context.aliases if item.alias == alias), None
    )
    if value is None or (kind is not None and value.ref.kind != kind):
        raise EvidenceValidationFailure("ref", "unknown_or_wrong_kind_ref")
    return value


def resolve_object(
    context: DesignContext,
    alias: str,
    *,
    field: str = "ref",
    object_kind: ObjectKind | None = None,
) -> ArchitectureObject:
    binding: DesignAlias | None = next(
        (item for item in context.aliases if item.alias == alias), None
    )
    expected: str = f"object.{object_kind}" if object_kind is not None else "object"
    if binding is None:
        raise EvidenceValidationFailure(
            field, f"alias={alias} actual=missing expected={expected}; unknown_ref"
        )
    if binding.ref.kind != SubjectKind.OBJECT:
        raise EvidenceValidationFailure(
            field, f"alias={alias} actual={binding.ref.kind} expected={expected}; wrong_kind_ref"
        )
    component: ArchitectureObject | None = next(
        (item for item in context.model.objects if item.id == binding.ref.id), None
    )
    if component is None:
        raise EvidenceValidationFailure(
            field, f"alias={alias} actual=missing_object expected={expected}; unknown_ref"
        )
    if object_kind is not None and component.kind != object_kind:
        raise EvidenceValidationFailure(
            field,
            f"alias={alias} actual=object.{component.kind} expected={expected}; wrong_kind_ref",
        )
    return component


def validate_citations(
    citations: list[DesignCitation],
    context: DesignContext,
    field: str,
) -> None:
    seen: set[tuple[str, str]] = set()
    index: int
    citation: DesignCitation
    for index, citation in enumerate(citations):
        binding: DesignAlias = resolve_alias(context, citation.ref)
        if citation.quote not in binding.text:
            raise EvidenceValidationFailure(
                f"{field}.{index}.quote", "quote_not_in_referenced_fact"
            )
        key: tuple[str, str] = citation.ref, citation.quote
        if key in seen:
            raise EvidenceValidationFailure(f"{field}.{index}", "duplicate_citation")
        seen.add(key)


def validate_design(response: DesignResponse, context: DesignContext) -> None:
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput = (
        response.result
    )
    if isinstance(result, DesignNeedsInput):
        validate_citations(result.available_evidence, context, "result.available_evidence")
        return
    expected: str = {
        "component_responsibility": "propose",
        "data_flows": "propose_data_flow",
        "interactions": "propose_interactions",
    }[context.design_scope]
    if result.tag != expected:
        raise EvidenceValidationFailure("result.tag", "operation_outside_confirmed_design_scope")
    selected: DesignAlias = resolve_alias(context, result.requirement_ref, SubjectKind.REQUIREMENT)
    if selected.analysis_ref is not None:
        raise EvidenceValidationFailure(
            "result.requirement_ref", "expected_selected_requirement_record"
        )
    if (selected.ref.id, selected.ref.revision) != (
        context.requirement_ref.id,
        context.requirement_ref.revision,
    ):
        raise EvidenceValidationFailure("result.requirement_ref", "different_selected_requirement")
    validate_citations(result.rationale.evidence, context, "result.rationale.evidence")
    if not any(item.ref == selected.alias for item in result.rationale.evidence):
        raise EvidenceValidationFailure(
            "result.rationale.evidence", "selected_requirement_not_cited"
        )
    validate_citations(result.alternative.evidence, context, "result.alternative.evidence")
    if isinstance(result, DesignDataProposal):
        validate_data_operations(result, context)
    elif isinstance(result, DesignInteractionProposal):
        validate_interaction_operations(result, context)
        validate_exception_uses(result, context)
    else:
        validate_choice(result, context, validate_candidates(result, context))


def validate_candidates(result: DesignProposal, context: DesignContext) -> set[str]:
    candidates: set[str] = set()
    index: int
    candidate: CandidateAssessment
    for index, candidate in enumerate(result.considered_candidates):
        component: ArchitectureObject = resolve_object(
            context,
            candidate.existing_ref,
            field=f"result.considered_candidates.{index}.existing_ref",
        )
        if component.kind != ObjectKind.COMPONENT or candidate.existing_ref in candidates:
            raise EvidenceValidationFailure(
                "result.considered_candidates", "invalid_or_duplicate_candidate"
            )
        candidates.add(candidate.existing_ref)
        validate_citations(
            candidate.reason.evidence,
            context,
            f"result.considered_candidates.{index}.reason.evidence",
        )
    return candidates


def validate_choice(result: DesignProposal, context: DesignContext, candidates: set[str]) -> None:
    if isinstance(result.choice, ReuseComponent):
        validate_reuse(result, context, candidates)
        return
    choice: CreateInternalComponent = result.choice
    # Mirror the Domain owner invariant before candidate construction for precise correction.
    resolve_object(
        context, choice.owner_ref, field="result.choice.owner_ref", object_kind=ObjectKind.SYSTEM
    )
    if any(str(item.id) == choice.local_key for item in context.model.objects):
        raise EvidenceValidationFailure(
            "result.choice.local_key", "local_key_is_existing_identifier"
        )
    if any(
        normalized(choice.responsibility) in documented_responsibilities(item)
        for item in context.model.objects
        if item.kind == ObjectKind.COMPONENT
    ):
        raise EvidenceValidationFailure(
            "result.choice.responsibility", "documented_responsibility_already_exists"
        )


def validate_reuse(result: DesignProposal, context: DesignContext, candidates: set[str]) -> None:
    if not isinstance(result.choice, ReuseComponent):
        raise EvidenceValidationFailure("result.choice", "expected_reuse_component")
    component: ArchitectureObject = resolve_object(
        context, result.choice.existing_ref, field="result.choice.existing_ref"
    )
    if component.kind != ObjectKind.COMPONENT:
        raise EvidenceValidationFailure("result.choice.existing_ref", "expected_component")
    if result.choice.existing_ref not in candidates:
        raise EvidenceValidationFailure(
            "result.considered_candidates", "selected_component_not_considered"
        )
    assessment: CandidateAssessment = next(
        item
        for item in result.considered_candidates
        if item.existing_ref == result.choice.existing_ref
    )
    facts: tuple[str, ...] = responsibility_facts(component)
    citations: list[DesignCitation] = [*result.rationale.evidence, *assessment.reason.evidence]
    if not any(
        item.ref == result.choice.existing_ref and any(item.quote in fact for fact in facts)
        for item in citations
    ):
        raise EvidenceValidationFailure(
            "result.choice.existing_ref", "responsibility_fact_not_cited"
        )
    validate_role_assignment(context, component)


def normalized(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(".")


def documented_responsibilities(value: ArchitectureObject) -> set[str]:
    return {normalized(item) for item in responsibility_facts(value)}


def responsibility_facts(value: ArchitectureObject) -> tuple[str, ...]:
    responsibilities: list[str] = list(value.provenance.basis)
    attribute: Attribute
    for attribute in value.attributes:
        if attribute.name in {"responsibility", "responsibilities"}:
            if isinstance(attribute.value, str):
                responsibilities.append(attribute.value)
            elif isinstance(attribute.value, tuple):
                responsibilities.extend(attribute.value)
    return tuple(responsibilities)


def active_object(context: DesignContext, ref: str, field: str) -> ArchitectureObject:
    value: ArchitectureObject = resolve_object(context, ref, field=field)
    if value.kind in {ObjectKind.DATA, ObjectKind.INTERFACE}:
        raise EvidenceValidationFailure(field, "expected_active_object")
    return value


def resolve_flow(context: DesignContext, ref: str) -> Relationship:
    alias: DesignAlias = resolve_alias(context, ref, SubjectKind.RELATIONSHIP)
    value: Relationship = next(
        item for item in context.model.relationships if item.id == alias.ref.id
    )
    if value.kind != RelationshipKind.DATA_FLOW:
        raise EvidenceValidationFailure("existing_ref", "expected_data_flow")
    return value


def validate_data_operations(result: DesignDataProposal, context: DesignContext) -> None:
    keys: set[str] = set()
    existing: set[str] = set()
    local_data: set[str] = {
        item.local_key for item in result.operations if isinstance(item, DataSetOperation)
    }
    validate_data_subject(result, context)
    operation: DataSetOperation | DataFlowOperation
    for operation in result.operations:
        validate_operation_identity(operation, keys, existing)
        validate_citations(operation.evidence, context, "operations.evidence")
        if isinstance(operation, DataSetOperation):
            validate_data_set(operation, context)
        else:
            validate_data_flow(operation, context, local_data)


def validate_data_set(operation: DataSetOperation, context: DesignContext) -> None:
    if operation.existing_ref is not None:
        resolve_object(context, operation.existing_ref, object_kind=ObjectKind.DATA)
    active_object(context, operation.owner_ref, "operations.owner_ref")
    if operation.storage_ref is not None:
        active_object(context, operation.storage_ref, "operations.storage_ref")


def validate_data_flow(
    operation: DataFlowOperation, context: DesignContext, local_data: set[str]
) -> None:
    if operation.existing_ref is not None:
        resolve_flow(context, operation.existing_ref)
    flow_endpoint(context, operation.source_ref, "operations.source_ref")
    flow_endpoint(context, operation.target_ref, "operations.target_ref")
    if operation.source_ref == operation.target_ref:
        raise EvidenceValidationFailure("operations.target_ref", "same_flow_endpoints")
    if len(set(operation.data_refs)) != len(operation.data_refs):
        raise EvidenceValidationFailure("operations.data_refs", "duplicate_data_ref")
    ref: str
    for ref in operation.data_refs:
        if ref not in local_data:
            resolve_object(context, ref, field="operations.data_refs", object_kind=ObjectKind.DATA)


def flow_endpoint(context: DesignContext, ref: str, field: str) -> None:
    if resolve_object(context, ref, field=field).kind == ObjectKind.INTERFACE:
        raise EvidenceValidationFailure(field, "expected_data_flow_endpoint")


def validate_component_response(response: ComponentDesignResponse, context: DesignContext) -> None:
    validate_design(DesignResponse(result=response.result), context)


def validate_data_response(response: DataDesignResponse, context: DesignContext) -> None:
    validate_design(DesignResponse(result=response.result), context)


def validate_data_subject(result: DesignDataProposal, context: DesignContext) -> None:
    if context.data_subject_id is not None and not any(
        operation.existing_ref is not None
        and resolve_alias(context, operation.existing_ref).ref.id == context.data_subject_id
        for operation in result.operations
    ):
        raise EvidenceValidationFailure(
            "operations.existing_ref", "selected_data_subject_not_updated"
        )


def validate_operation_identity(
    operation: DataSetOperation | DataFlowOperation, keys: set[str], existing: set[str]
) -> None:
    if operation.local_key in keys:
        raise EvidenceValidationFailure("operations.local_key", "duplicate_local_key")
    keys.add(operation.local_key)
    if operation.existing_ref is not None:
        if operation.existing_ref in existing:
            raise EvidenceValidationFailure("operations.existing_ref", "duplicate_update")
        existing.add(operation.existing_ref)
    if len(operation.clear_fields) != len(set(operation.clear_fields)) or any(
        getattr(operation, field) is not None for field in operation.clear_fields
    ):
        raise EvidenceValidationFailure("operations.clear_fields", "conflicting_or_duplicate_clear")


def validate_interaction_response(
    response: InteractionDesignResponse, context: DesignContext
) -> None:
    validate_design(DesignResponse(result=response.result), context)


def resolve_interaction(context: DesignContext, ref: str) -> Relationship:
    identifier: UUID = resolve_alias(context, ref, SubjectKind.RELATIONSHIP).ref.id
    value: Relationship = next(
        item for item in context.model.relationships if item.id == identifier
    )
    if value.kind != RelationshipKind.INTERACTION:
        raise EvidenceValidationFailure("operations.existing_ref", "expected_interaction")
    return value


def validate_interaction_operations(
    result: DesignInteractionProposal, context: DesignContext
) -> None:
    keys: set[str] = set()
    existing: set[str] = set()
    interfaces: dict[str, InterfaceOperation] = {
        item.local_key: item for item in result.operations if isinstance(item, InterfaceOperation)
    }
    flow_refs: set[str] = set()
    for operation in result.operations:
        validate_interaction_identity(operation, keys, existing)
        validate_citations(operation.evidence, context, "operations.evidence")
        if isinstance(operation, InterfaceOperation):
            validate_interface_operation(operation, context)
        else:
            validate_interaction(operation, context, interfaces, flow_refs)
    if context.interaction_subject_id is not None and not any(
        resolve_alias(context, ref).ref.id == context.interaction_subject_id for ref in existing
    ):
        raise EvidenceValidationFailure(
            "operations.existing_ref", "selected_interaction_subject_not_updated"
        )


def validate_interaction_identity(
    operation: InterfaceOperation | InteractionOperation, keys: set[str], existing: set[str]
) -> None:
    if operation.local_key in keys:
        raise EvidenceValidationFailure("operations.local_key", "duplicate_local_key")
    keys.add(operation.local_key)
    if operation.existing_ref is not None:
        if operation.existing_ref in existing:
            raise EvidenceValidationFailure("operations.existing_ref", "duplicate_update")
        existing.add(operation.existing_ref)


def validate_interface_operation(operation: InterfaceOperation, context: DesignContext) -> None:
    active_object(context, operation.owner_ref, "operations.owner_ref")
    if operation.existing_ref is not None:
        resolve_object(context, operation.existing_ref, object_kind=ObjectKind.INTERFACE)


def validate_interaction(
    operation: InteractionOperation,
    context: DesignContext,
    interfaces: dict[str, InterfaceOperation],
    flow_refs: set[str],
) -> None:
    initiator: ArchitectureObject = active_object(
        context, operation.initiator_ref, "operations.initiator_ref"
    )
    receiver: ArchitectureObject = active_object(
        context, operation.receiver_ref, "operations.receiver_ref"
    )
    if operation.initiator_ref == operation.receiver_ref:
        raise EvidenceValidationFailure("operations.receiver_ref", "same_interaction_endpoints")
    previous: Relationship | None = (
        resolve_interaction(context, operation.existing_ref) if operation.existing_ref else None
    )
    local: InterfaceOperation | None = interfaces.get(operation.interface_ref)
    owner: ArchitectureObject | None = resolve_object(context, local.owner_ref) if local else None
    if local is None:
        interface: ArchitectureObject = resolve_object(
            context, operation.interface_ref, object_kind=ObjectKind.INTERFACE
        )
        owner_id: UUID | None = interface.owner_id
    else:
        owner_id = owner.id if owner else None
    if owner_id != receiver.id:
        raise EvidenceValidationFailure(
            "operations.interface_ref", "interface_owner_must_be_call_receiver"
        )
    validate_call_flow_links(context, operation, previous, initiator.id, receiver.id, flow_refs)


def validate_call_flow_links(
    context: DesignContext,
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
        validate_retained_flow_pairs(context, previous, endpoints)
    for ref in operation.flow_refs:
        validate_new_flow_ref(context, ref, previous, unchanged_ends, endpoints)


def validate_retained_flow_pairs(
    context: DesignContext, previous: Relationship | None, endpoints: set[UUID]
) -> None:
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


def validate_new_flow_ref(
    context: DesignContext,
    ref: str,
    previous: Relationship | None,
    unchanged_ends: bool,
    endpoints: set[UUID],
) -> None:
    flow: Relationship = resolve_flow(context, ref)
    retained: bool = (
        unchanged_ends and previous is not None and flow.semantics.interaction_id == previous.id
    )
    if not retained and {flow.source_id, flow.target_id} != endpoints:
        raise EvidenceValidationFailure("operations.flow_refs", "flow_endpoints_do_not_match_call")
    if flow.semantics.interaction_id is not None and (
        previous is None or flow.semantics.interaction_id != previous.id
    ):
        raise EvidenceValidationFailure("operations.flow_refs", "flow_linked_to_other_interaction")
