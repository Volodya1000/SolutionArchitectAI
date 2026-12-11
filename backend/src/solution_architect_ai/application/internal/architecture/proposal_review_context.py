"""Rebuild the exact frozen input, retaining revision feedback in its manifest."""

from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design_context import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
    build_context,
    focus_data_subject,
)
from solution_architect_ai.application.internal.architecture.proposal_revision import (
    attach_previous_proposal,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    REVIEW,
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def proposal_context(record: ProposalRecord, model: ArchitectureModel) -> DesignContext:
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(record.context_json)
    context: DesignContext = build_context(
        model,
        EntityRevision(record.command.requirement_id, record.command.requirement_revision),
        record.command.view_id,
        record.command.request_text,
        record.command.feedback,
        record.command.design_scope,
    )
    context = focus_data_subject(context, record.command.data_subject_id)
    if manifest.previous_proposal is not None:
        context = attach_previous_proposal(context, manifest.previous_proposal)
    if (
        context.manifest_json != record.context_json
        or context.input_digest != record.view.input_digest
    ):
        raise ArchitectureFailure("proposal_review_conflict", "Контекст предложения изменился")
    return context


def saved_applicability(record: ProposalRecord) -> ApplicabilityReview | None:
    try:
        return (
            REVIEW.validate_json(record.applicability_json) if record.applicability_json else None
        )
    except ValidationError:
        raise ArchitectureFailure(
            "proposal_review_conflict", "Проверка применимости повреждена"
        ) from None
