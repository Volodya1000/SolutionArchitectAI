"""Reproduce a reviewed proposal without changing its allocated identities."""

from hashlib import sha256

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.dialogue.candidate import (
    dialogue_preview,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import (
    DialogueContext,
    dialogue_context,
)
from solution_architect_ai.application.internal.architecture.initial.candidate import (
    allocate,
    initial_preview,
)
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    validate_review_basis,
)
from solution_architect_ai.application.internal.architecture.proposals.first_design_review import (
    first_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight_validation import (
    effective_proposal_base,
    validate_proposal_binding,
    validate_proposal_model,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_review_context import (
    proposal_context,
    saved_applicability,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.dialogue import DialogueReview
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    FirstReview,
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalRequirement,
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
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def require_review(record: ProposalRecord, command: ProposalCommand) -> None:
    if record.view.first_design and record.view.first_design.needs_consent:
        raise ArchitectureFailure(
            "proposal_review_conflict", "Сначала рассмотрите каждое допущение"
        )
    if (
        record.view.base_version != command.expected_version
        or record.view.review_digest is None
        or record.view.review_digest != command.expected_review_digest
    ):
        raise ArchitectureFailure(
            "proposal_review_conflict", "Откройте точную карточку предложения ещё раз"
        )


def reproduce_first(
    record: ProposalRecord, base: VerifiedProposalBase, codec: ArchitectureCodec
) -> tuple[FirstDesignContext, DesignPreview, ProposalView]:
    if not isinstance(record.command, StartFirstDesign):
        raise ValueError("Expected initial design")
    review: FirstReview = FirstReview.model_validate_json(record.response_json or "")
    basis: FirstDesignBasis | ProposalRequirement = record.view.requirement
    if (
        not isinstance(basis, FirstDesignBasis)
        or record.view.view_id != allocate(basis.namespace, "view")
        or review.selection != record.command.selection
        or review != record.view.first_design
    ):
        raise ValueError("Invalid saved first design")
    validate_review_basis(base.model, record.command, basis)
    context: FirstDesignContext = first_context(base.model, base.mitigations, basis.previous)
    reproduced: DesignPreview = initial_preview(context, record.view, review, codec)
    expected: ProposalView = first_view(record, context, review, reproduced)
    if record.state.generation != ProposalState.from_view(expected).generation:
        raise ValueError("Review contents changed")
    return context, reproduced, expected


def reproduce(
    record: ProposalRecord, base: VerifiedProposalBase, codec: ArchitectureCodec
) -> tuple[DesignContext | FirstDesignContext, DesignPreview, ProposalView]:
    if isinstance(record.command, StartDialogue):
        context_dialogue: DialogueContext = dialogue_context(
            base.model, record.command, record.view.feedback
        )
        reply: DialogueReview = DialogueReview.model_validate_json(record.response_json or "")
        previewed: DesignPreview = dialogue_preview(
            context_dialogue, reply, record.view.proposal_id, codec
        )
        reviewed: ProposalView = first_view(record, context_dialogue, reply, previewed)
        if record.state.generation != ProposalState.from_view(reviewed).generation:
            raise ValueError("Dialogue review changed")
        return context_dialogue, previewed, reviewed
    if isinstance(record.command, StartFirstDesign):
        return reproduce_first(record, base, codec)
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    context: DesignContext = proposal_context(record, base.model)
    reproduced: DesignPreview = preview(
        context,
        response,
        record.view.proposal_id,
        codec,
        applicability=saved_applicability(record),
    )
    if reproduced.status != "ready":
        raise ValueError("Invalid candidate")
    expected: ProposalView = preview_view(
        record.state.generation_input(), response, reproduced, record.pins_json, context
    )
    return context, reproduced, expected


def validated_candidate(
    record: ProposalRecord, base: VerifiedProposalBase, codec: ArchitectureCodec
) -> ArchitectureModel:
    try:
        pins: ProposalBasePins = TypeAdapter(ProposalBasePins).validate_json(record.pins_json)
        context: DesignContext | FirstDesignContext
        reproduced: DesignPreview
        expected: ProposalView
        context, reproduced, expected = reproduce(record, base, codec)
    except ValueError:
        raise ArchitectureFailure(
            "proposal_review_conflict", "Сохранённое предложение не прошло проверку"
        ) from None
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
    return VerifiedProposalBase(model, pins, verified.mitigations)
