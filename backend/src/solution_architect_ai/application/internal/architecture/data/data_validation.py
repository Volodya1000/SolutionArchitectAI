from solution_architect_ai.application.internal.architecture.design.design_evidence import (
    validate_citations,
)
from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
    OperationReferenceRegistry,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DataFlowOperation,
    DataSetOperation,
    DesignDataProposal,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.model import (
    ObjectKind,
)


def validate_data_operations(
    result: DesignDataProposal, references: DesignReferenceResolver
) -> None:
    references_seen: OperationReferenceRegistry = OperationReferenceRegistry()
    local_data: set[str] = {
        item.local_key for item in result.operations if isinstance(item, DataSetOperation)
    }
    _validate_data_subject(result, references)
    operation: DataSetOperation | DataFlowOperation
    for operation in result.operations:
        references_seen.claim_reference(operation.local_key, operation.existing_ref)
        _validate_clear_fields(operation)
        validate_citations(operation.evidence, references, "operations.evidence")
        if isinstance(operation, DataSetOperation):
            _validate_data_set(operation, references)
        else:
            _validate_data_flow(operation, references, local_data)


def _validate_data_set(operation: DataSetOperation, references: DesignReferenceResolver) -> None:
    if operation.existing_ref is not None:
        references.resolve_object(operation.existing_ref, object_kind=ObjectKind.DATA)
    references.active_object(operation.owner_ref, "operations.owner_ref")
    if operation.storage_ref is not None:
        references.active_object(operation.storage_ref, "operations.storage_ref")


def _validate_data_flow(
    operation: DataFlowOperation, references: DesignReferenceResolver, local_data: set[str]
) -> None:
    if operation.existing_ref is not None:
        references.resolve_flow(operation.existing_ref)
    _flow_endpoint(references, operation.source_ref, "operations.source_ref")
    _flow_endpoint(references, operation.target_ref, "operations.target_ref")
    if operation.source_ref == operation.target_ref:
        raise EvidenceValidationFailure("operations.target_ref", "same_flow_endpoints")
    if len(set(operation.data_refs)) != len(operation.data_refs):
        raise EvidenceValidationFailure("operations.data_refs", "duplicate_data_ref")
    ref: str
    for ref in operation.data_refs:
        if ref not in local_data:
            references.resolve_object(
                ref, field="operations.data_refs", object_kind=ObjectKind.DATA
            )


def _flow_endpoint(references: DesignReferenceResolver, ref: str, field: str) -> None:
    if references.resolve_object(ref, field=field).kind == ObjectKind.INTERFACE:
        raise EvidenceValidationFailure(field, "expected_data_flow_endpoint")


def _validate_data_subject(result: DesignDataProposal, references: DesignReferenceResolver) -> None:
    context: DesignContext = references.context
    if context.data_subject_id is not None and not any(
        operation.existing_ref is not None
        and references.resolve_alias(operation.existing_ref).ref.id == context.data_subject_id
        for operation in result.operations
    ):
        raise EvidenceValidationFailure(
            "operations.existing_ref", "selected_data_subject_not_updated"
        )


def _validate_clear_fields(operation: DataSetOperation | DataFlowOperation) -> None:
    if len(operation.clear_fields) != len(set(operation.clear_fields)) or any(
        getattr(operation, field) is not None for field in operation.clear_fields
    ):
        raise EvidenceValidationFailure("operations.clear_fields", "conflicting_or_duplicate_clear")
