from solution_architect_ai.application.internal.architecture.data.data_validation import (
    validate_data_operations,
)
from solution_architect_ai.application.internal.architecture.design.component_validation import (
    validate_candidates,
    validate_choice,
)
from solution_architect_ai.application.internal.architecture.evidence.citations import (
    validate_citations,
)
from solution_architect_ai.application.internal.architecture.evidence.references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_exceptions import (
    validate_exception_uses,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_validation import (
    validate_interaction_operations,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentDesignResponse,
    DataDesignResponse,
    DesignDataProposal,
    DesignInteractionProposal,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    InteractionDesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind


def validate_design(response: DesignResponse, context: DesignContext) -> None:
    references: DesignReferenceResolver = DesignReferenceResolver(context)
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput = (
        response.result
    )
    if isinstance(result, DesignNeedsInput):
        validate_citations(result.available_evidence, references, "result.available_evidence")
        return
    expected: str = {
        "component_responsibility": "propose",
        "data_flows": "propose_data_flow",
        "interactions": "propose_interactions",
    }[context.design_scope]
    if result.tag != expected:
        raise EvidenceValidationFailure("result.tag", "operation_outside_confirmed_design_scope")
    selected: DesignAlias = references.resolve_alias(
        result.requirement_ref, SubjectKind.REQUIREMENT
    )
    if selected.analysis_ref is not None:
        raise EvidenceValidationFailure(
            "result.requirement_ref",
            "expected_selected_requirement_record",
            rule="expected_selected_requirement_record",
        )
    if (selected.ref.id, selected.ref.revision) != (
        context.requirement_ref.id,
        context.requirement_ref.revision,
    ):
        raise EvidenceValidationFailure(
            "result.requirement_ref",
            "different_selected_requirement",
            rule="different_selected_requirement",
        )
    validate_citations(result.rationale.evidence, references, "result.rationale.evidence")
    if not any(item.ref == selected.alias for item in result.rationale.evidence):
        raise EvidenceValidationFailure(
            "result.rationale.evidence",
            "selected_requirement_not_cited",
            rule="selected_requirement_not_cited",
        )
    validate_citations(result.alternative.evidence, references, "result.alternative.evidence")
    if isinstance(result, DesignDataProposal):
        validate_data_operations(result, references)
    elif isinstance(result, DesignInteractionProposal):
        validate_interaction_operations(result, references)
        validate_exception_uses(result, context)
    else:
        validate_choice(result, references, validate_candidates(result, references))


def validate_component_response(response: ComponentDesignResponse, context: DesignContext) -> None:
    validate_design(DesignResponse(result=response.result), context)


def validate_data_response(response: DataDesignResponse, context: DesignContext) -> None:
    validate_design(DesignResponse(result=response.result), context)


def validate_interaction_response(
    response: InteractionDesignResponse, context: DesignContext
) -> None:
    validate_design(DesignResponse(result=response.result), context)
