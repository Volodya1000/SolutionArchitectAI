from dataclasses import replace
from uuid import UUID

from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
    serialize_manifest,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight_sources import (
    required_source_pins,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    canonical_json,
    digest_text,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentChoice,
    CreateInternalComponent,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
    PreviousChange,
    PreviousChoice,
    PreviousGround,
    PreviousProposal,
    PreviousReference,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import source_pin_input_digest


class SavedAliasManifest(BaseModel):
    aliases: tuple[DesignAlias, ...]


def attach_previous_proposal(context: DesignContext, previous: PreviousProposal) -> DesignContext:
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(context.manifest_json)
    revision: DesignContextManifest = replace(
        manifest, context_version="design-context-revision-1", previous_proposal=previous
    )
    encoded: str = serialize_manifest(revision)
    return replace(
        context,
        manifest_json=encoded,
        input_digest=digest_text(encoded),
        previous_proposal=previous,
    )


def require_revision_parent(parent: ProposalRecord, chat_id: UUID, command: StartProposal) -> None:
    if (
        parent.view.chat_id != chat_id
        or not isinstance(parent.command, StartProposal)
        or parent.command.requirement_id != command.requirement_id
        or parent.command.design_scope != command.design_scope
        or parent.command.discussion != command.discussion
    ):
        raise Missing("parent_proposal")
    if command.discussion is None or parent.view.status != ProposalStatus.REJECTED:
        require_transition(parent.view.status, ProposalAction.REVISE)


def require_current_source_coverage(parent: ArchitectureModel, current: ArchitectureModel) -> None:
    # A child's result can quote its parent. Its frozen base must retain every source
    # needed to authorize that text when the child is read later.
    current_pins: set[str] = {
        source_pin_input_digest(pin) for pin in current.sources if isinstance(pin, SourcePin)
    }
    if any(
        source_pin_input_digest(pin) not in current_pins for pin in required_source_pins(parent)
    ):
        raise ProposalFailure(
            ProposalErrorCode.SOURCE_PIN_UNVERIFIABLE,
            "Previous proposal requires source evidence absent from the current base",
        )


def _previous_reference(
    ref: str, historical: dict[str, DesignAlias], current: DesignContext
) -> PreviousReference:
    saved: DesignAlias = historical[ref]
    alias: str | None = next(
        (
            item.alias
            for item in current.aliases
            if item.ref == saved.ref and item.analysis_ref == saved.analysis_ref
        ),
        None,
    )
    return PreviousReference(saved.text[:300], alias)


def _previous_choice(
    result: DesignProposal, historical: dict[str, DesignAlias], current: DesignContext
) -> PreviousChoice:
    choice: ComponentChoice = result.choice
    if isinstance(choice, CreateInternalComponent):
        owner: PreviousReference = _previous_reference(choice.owner_ref, historical, current)
        return PreviousChoice(
            choice.tag,
            PreviousReference(choice.name, None),
            owner,
            choice.responsibility[:600],
            choice.necessity[:600],
        )
    return PreviousChoice(choice.tag, _previous_reference(choice.existing_ref, historical, current))


def previous_proposal(
    parent: ProposalRecord, current: DesignContext, feedback: str
) -> PreviousProposal:
    view: ProposalView = parent.view
    if parent.response_json is None:
        return PreviousProposal(view.status, feedback, None, None, None, None, (), ())
    try:
        response: DesignResponse = DesignResponse.model_validate_json(parent.response_json)
        manifest: SavedAliasManifest = SavedAliasManifest.model_validate_json(parent.context_json)
        historical: dict[str, DesignAlias] = {item.alias: item for item in manifest.aliases}
        choice: PreviousChoice | None = (
            _previous_choice(response.result, historical, current)
            if isinstance(response.result, DesignProposal)
            else None
        )
        grounds: tuple[PreviousGround, ...] = tuple(
            PreviousGround(_previous_reference(item.ref, historical, current), item.quote[:300])
            for item in view.evidence[:8]
        )
    except (ValidationError, KeyError):
        raise ProposalFailure(
            ProposalErrorCode.SNAPSHOT_CORRUPT, "Сохранённый результат предложения недоступен"
        ) from None
    if current.design_scope == "interactions":
        grounds = tuple(dict.fromkeys(grounds))
    return PreviousProposal(
        view.status,
        feedback,
        choice,
        view.rationale,
        view.alternative,
        view.question,
        grounds,
        tuple(
            PreviousChange(
                item.path,
                _historical_value(item.before, current.design_scope == "interactions"),
                _historical_value(item.after, current.design_scope == "interactions"),
            )
            for item in view.diff[:8]
        ),
    )


def _historical_value(value: str | None, interactions: bool) -> str | None:
    if value is None:
        return None
    if not interactions:
        return value[:600]
    record: JsonValue = TypeAdapter(JsonValue).validate_json(value)
    if not isinstance(record, dict):
        return value[:600]
    fields: set[str] = {
        "name",
        "kind",
        "owner_id",
        "source_id",
        "target_id",
        "semantics",
        "attributes",
        "viewpoint",
        "status",
    }
    compact: dict[str, JsonValue] = {
        key: item
        for key, item in record.items()
        if key in fields and item is not None and item != []
    }
    return canonical_json(compact)
