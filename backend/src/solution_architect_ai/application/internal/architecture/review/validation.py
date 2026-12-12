from uuid import UUID

from solution_architect_ai.application.internal.architecture.applicability.roles import (
    DesignRuleFailure,
)
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignDataProposal,
    DesignInteractionProposal,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue


def checked_proposal(
    context: DesignContext,
    response: DesignResponse,
) -> DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignPreview:
    try:
        validate_design(response, context)
    except DesignRuleFailure as error:
        return DesignPreview(DesignPreviewStatus.INVALID, diagnostics=(error.issue,))
    except EvidenceValidationFailure as error:
        return DesignPreview(
            DesignPreviewStatus.INVALID,
            diagnostics=(
                ValidationIssue("design_reference_invalid", None, error.field_path, error.reason),
            ),
        )
    if isinstance(response.result, DesignNeedsInput):
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT)
    if context.model.scope is None:
        return DesignPreview(
            DesignPreviewStatus.INVALID,
            diagnostics=(
                ValidationIssue(
                    "task_scope_required",
                    None,
                    "scope",
                    "Assignment identity requires the server task scope",
                ),
            ),
        )
    return response.result


def identifier_conflict(identifier: UUID) -> DesignPreview:
    return DesignPreview(
        DesignPreviewStatus.CONFLICT,
        diagnostics=(
            ValidationIssue(
                "generated_identifier_conflict",
                identifier,
                "id",
                "A preallocated identity is already present; no existing record can be replaced",
            ),
        ),
    )
