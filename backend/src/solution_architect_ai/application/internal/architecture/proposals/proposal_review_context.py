"""Rebuild the exact frozen input, retaining revision feedback in its manifest."""

from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    attach_discussion,
    focus_data_subject,
    focus_interaction_subject,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_revision import (
    attach_previous_proposal,
)
from solution_architect_ai.application.internal.architecture.sketches.sketch_proposal_context import (
    attach_sketch_snapshot,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    REVIEW,
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.models.inbound.discussion_basis import DiscussionBasis
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def proposal_context(record: ProposalRecord, model: ArchitectureModel) -> DesignContext:
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(record.context_json)
    context: DesignContext = build_context(
        model,
        EntityRevision(
            record.scoped_command.requirement_id, record.scoped_command.requirement_revision
        ),
        record.scoped_command.view_id,
        record.scoped_command.request_text,
        record.scoped_command.feedback,
        record.scoped_command.design_scope,
    )
    context = focus_data_subject(context, record.scoped_command.data_subject_id)
    context = focus_interaction_subject(context, record.scoped_command.interaction_subject_id)
    context = _with_discussion(record, context)
    if manifest.previous_proposal is not None:
        context = attach_previous_proposal(context, manifest.previous_proposal)
    # Reconstruct original attachments.
    return _with_sketch(record, manifest, context)


def _with_discussion(record: ProposalRecord, context: DesignContext) -> DesignContext:
    basis: DiscussionBasis | None = record.view.discussion
    if record.scoped_command.discussion != (basis.selection if basis else None):
        raise ArchitectureFailure("proposal_review_conflict", "Нарушена привязка редакции")
    if basis is not None:
        context = attach_discussion(context, basis)
    return context


def _with_sketch(
    record: ProposalRecord, manifest: DesignContextManifest, context: DesignContext
) -> DesignContext:
    # The proposal journal freezes the task/chat-authorized sketch at admission.
    # Reuse that immutable snapshot rather than resolving a later chat selection.
    if (
        record.scoped_command.source_sketch_id != record.view.source_sketch_id
        or record.scoped_command.source_sketch_id
        != (manifest.source_sketch.sketch_id if manifest.source_sketch else None)
        or (
            manifest.source_sketch is not None
            and manifest.source_sketch.model_digest != record.view.base_digest
        )
    ):
        raise ArchitectureFailure("proposal_review_conflict", "Основание эскиза изменилось")
    if manifest.source_sketch is not None:
        context = attach_sketch_snapshot(context, manifest.source_sketch)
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
