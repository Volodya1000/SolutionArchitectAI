from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.data.data_design import data_candidate
from solution_architect_ai.application.internal.architecture.design.assignment_review import (
    assignment_review,
)
from solution_architect_ai.application.internal.architecture.design.candidate_diff import (
    describe_candidate,
)
from solution_architect_ai.application.internal.architecture.design.component_candidate import (
    assignment_candidate,
    chosen_component,
)
from solution_architect_ai.application.internal.architecture.design.design_readiness import (
    readiness_issues,
)
from solution_architect_ai.application.internal.architecture.design.preview_validation import (
    checked_proposal,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_design import (
    interaction_candidate,
)
from solution_architect_ai.application.internal.architecture.publication.applicability_review import (
    current_review,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignDataProposal,
    DesignInteractionProposal,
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
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
)


def preview(
    context: DesignContext,
    response: DesignResponse,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    *,
    applicability: ApplicabilityReview | None = None,
) -> DesignPreview:
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignPreview = (
        checked_proposal(context, response)
    )
    if isinstance(result, DesignPreview):
        return result
    if applicability is not None and not current_review(
        context, response, proposal_id, applicability
    ):
        return DesignPreview(
            DesignPreviewStatus.NEEDS_INPUT,
            diagnostics=(
                ValidationIssue(
                    "applicability_review_stale",
                    proposal_id,
                    "applicability",
                    "Контекст, выбранное решение или полный каталог изменились. Нужна новая проверка применимости.",
                ),
            ),
        )
    if isinstance(result, DesignDataProposal | DesignInteractionProposal):
        return _preview_data(context, result, proposal_id, codec, applicability)
    if context.model.scope is None:
        raise ValueError("A checked proposal requires a task scope")
    decision_id: UUID = uuid5(
        context.model.scope.task_id, f"component-responsibility/v1/{context.requirement_ref.id}"
    )
    component: ArchitectureObject = chosen_component(context, result, proposal_id)
    stopped: DesignPreview | None = assignment_review(
        context, result, component, decision_id, codec
    )
    if stopped is not None:
        return stopped
    assignment_issues: tuple[ValidationIssue, ...] = readiness_issues(
        context, result, applicability
    )
    if assignment_issues:
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT, diagnostics=assignment_issues)
    return assignment_candidate(context, result, proposal_id, codec, applicability)


def _preview_data(
    context: DesignContext,
    result: DesignDataProposal | DesignInteractionProposal,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    applicability: ApplicabilityReview | None,
) -> DesignPreview:
    issues: tuple[ValidationIssue, ...] = readiness_issues(context, result, applicability)
    if issues:
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT, diagnostics=issues)
    try:
        candidate, bindings = (
            interaction_candidate(context, result, proposal_id, applicability)
            if isinstance(result, DesignInteractionProposal)
            else data_candidate(context, result, proposal_id, applicability)
        )
    except EvidenceValidationFailure as error:
        return DesignPreview(
            DesignPreviewStatus.INVALID,
            diagnostics=(
                ValidationIssue("design_reference_invalid", None, error.field_path, error.reason),
            ),
        )
    return describe_candidate(context, candidate, proposal_id, codec, bindings)
