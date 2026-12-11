from dataclasses import replace
from uuid import UUID

from pydantic import BaseModel, ValidationError

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.design_context import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
)
from solution_architect_ai.application.internal.architecture.design_serialization import (
    canonical_payload,
    digest_text,
)
from solution_architect_ai.application.internal.architecture.proposal_lifecycle import (
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight_sources import (
    required_source_pins,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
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
    encoded: str = canonical_payload(revision, MANIFEST_ADAPTER)
    return replace(
        context,
        manifest_json=encoded,
        input_digest=digest_text(encoded),
        previous_proposal=previous,
    )


def require_revision_parent(parent: ProposalRecord, chat_id: UUID, command: StartProposal) -> None:
    if (
        parent.view.chat_id != chat_id
        or parent.command.requirement_id != command.requirement_id
        or parent.command.design_scope != command.design_scope
    ):
        raise Missing("parent_proposal")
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


def previous_reference(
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


def previous_choice(
    result: DesignProposal, historical: dict[str, DesignAlias], current: DesignContext
) -> PreviousChoice:
    choice = result.choice
    if isinstance(choice, CreateInternalComponent):
        owner: PreviousReference = previous_reference(choice.owner_ref, historical, current)
        return PreviousChoice(
            choice.tag,
            PreviousReference(choice.name, None),
            owner,
            choice.responsibility[:600],
            choice.necessity[:600],
        )
    return PreviousChoice(choice.tag, previous_reference(choice.existing_ref, historical, current))


def previous_proposal(
    parent: ProposalRecord, current: DesignContext, feedback: str
) -> PreviousProposal:
    view = parent.view
    if parent.response_json is None:
        return PreviousProposal(view.status, feedback, None, None, None, None, (), ())
    try:
        response: DesignResponse = DesignResponse.model_validate_json(parent.response_json)
        manifest: SavedAliasManifest = SavedAliasManifest.model_validate_json(parent.context_json)
        historical: dict[str, DesignAlias] = {item.alias: item for item in manifest.aliases}
        choice: PreviousChoice | None = (
            previous_choice(response.result, historical, current)
            if isinstance(response.result, DesignProposal)
            else None
        )
        grounds: tuple[PreviousGround, ...] = tuple(
            PreviousGround(previous_reference(item.ref, historical, current), item.quote[:300])
            for item in view.evidence[:8]
        )
    except (ValidationError, KeyError):
        raise ProposalFailure(
            ProposalErrorCode.SNAPSHOT_CORRUPT, "Сохранённый результат предложения недоступен"
        ) from None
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
                item.before[:600] if item.before is not None else None,
                item.after[:600] if item.after is not None else None,
            )
            for item in view.diff[:8]
        ),
    )
