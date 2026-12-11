"""Reproduce a reviewed proposal without changing its allocated identities."""

from hashlib import sha256

from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design_context import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
    build_context,
    focus_data_subject,
)
from solution_architect_ai.application.internal.architecture.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposal_mapping import preview_view
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight_validation import (
    effective_proposal_base,
    validate_proposal_binding,
    validate_proposal_model,
)
from solution_architect_ai.application.internal.architecture.proposal_review_context import (
    saved_applicability,
)
from solution_architect_ai.application.internal.architecture.proposal_revision import (
    attach_previous_proposal,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalView,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def require_review(record: ProposalRecord, command: ProposalCommand) -> None:
    if (
        record.view.base_version != command.expected_version
        or record.view.review_digest is None
        or record.view.review_digest != command.expected_review_digest
    ):
        raise ArchitectureFailure(
            "proposal_review_conflict", "Откройте точную карточку предложения ещё раз"
        )


def validated_candidate(
    record: ProposalRecord, base: VerifiedProposalBase, codec: ArchitectureCodec
) -> ArchitectureModel:
    try:
        pins: ProposalBasePins = TypeAdapter(ProposalBasePins).validate_json(record.pins_json)
        response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
        manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(record.context_json)
    except ValidationError:
        raise ArchitectureFailure(
            "proposal_review_conflict", "Сохранённое предложение не прошло проверку"
        ) from None
    context: DesignContext = build_context(
        base.model,
        EntityRevision(record.command.requirement_id, record.command.requirement_revision),
        record.command.view_id,
        record.command.request_text,
        record.command.feedback,
        record.command.design_scope,
    )
    context = focus_data_subject(context, record.command.data_subject_id)
    if manifest.previous_proposal is not None:
        context = attach_previous_proposal(context, manifest.previous_proposal)
    reproduced: DesignPreview = preview(
        context, response, record.view.proposal_id, codec, applicability=saved_applicability(record)
    )
    saved: DecodedModel = codec.decode(record.candidate_json or "")
    if (
        reproduced.status != "ready"
        or reproduced.candidate is None
        or saved.model is None
        or not saved.validation.valid
    ):
        raise ArchitectureFailure(
            "proposal_review_conflict", "Контекст или точный diff предложения изменился"
        )
    expected: ProposalView = preview_view(
        record.view, response, reproduced, record.pins_json, context
    )
    unchanged: tuple[bool, ...] = (
        pins == base.pins,
        record.base_json == codec.encode(base.model),
        record.view.base_version == pins.version,
        record.view.base_digest == pins.digest,
        record.view.base_head == pins.effective_base_head,
        record.view.observed_head == pins.observed_head,
        context.manifest_json == record.context_json,
        context.input_digest == record.view.input_digest,
        record.candidate_json == codec.encode(reproduced.candidate),
        record.candidate_json == codec.encode(saved.model),
        expected.candidate_digest == record.view.candidate_digest,
        expected.review_digest == record.view.review_digest,
        expected.diff == record.view.diff,
    )
    if not all(unchanged):
        raise ArchitectureFailure(
            "proposal_review_conflict", "Контекст или точный diff предложения изменился"
        )
    return saved.model


def locked_base(
    record: ProposalRecord,
    revision: DraftRevision | None,
    status: TaskArchitectureStatus,
    binding: TaskBinding,
    verified: VerifiedProposalBase,
    codec: ArchitectureCodec,
) -> VerifiedProposalBase:
    validate_proposal_binding(status, binding)
    if revision is None:
        raise ArchitectureFailure("proposal_base_changed", "Исходный черновик недоступен")
    model: ArchitectureModel = validate_proposal_model(
        revision, codec.decode(revision.canonical_json or revision.raw_json), status.binding
    )
    pins: ProposalBasePins = verified.pins
    if (
        revision.version != pins.version
        or sha256((revision.canonical_json or "").encode()).hexdigest() != pins.digest
        or revision.base_head != pins.literal_base_head
        or revision.canonical_json != record.base_json
    ):
        raise ArchitectureFailure("proposal_base_changed", "База предложения изменилась")
    if (
        effective_proposal_base(status, revision) != pins.effective_base_head
        or status.binding.head_sha != pins.recorded_head
        or status.binding.base_main_sha != pins.base_main_sha
        or status.observed_head != pins.observed_head
    ):
        raise ArchitectureFailure("proposal_base_changed", "База предложения изменилась")
    return VerifiedProposalBase(model, pins)
