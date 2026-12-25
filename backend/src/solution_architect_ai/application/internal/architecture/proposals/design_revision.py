"""Derive a comparison from a verified proposal or draft, independently of the active BRD."""

from typing import Literal
from uuid import UUID

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    interaction_row,
)
from solution_architect_ai.application.models.inbound.data_models import InteractionRow
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    PreviousItem,
    PreviousTransport,
    PriorDesign,
    StartFirstDesign,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import ApprovalStatus
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
)


def _has_design_origin(item: ArchitectureObject) -> bool:
    return any(
        attribute.name == "design_origin"
        and attribute.value in {"proposed_new", "documented_existing", "unconfirmed_external"}
        for attribute in item.attributes
    )


def _complete_logical_view(model: ArchitectureModel) -> bool:
    if model.scope is None or len(model.views) != 1 or len(model.folders) != 1:
        return False
    view: View = model.views[0]
    if view.viewpoint != "logical" or view.references or view.groups:
        return False
    # A call owns its transport interface. The interface is part of the catalogue
    # but has no separate node in a logical view.
    interfaces: set[UUID] = {o.id for o in model.objects if o.kind == ObjectKind.INTERFACE}
    object_ids: set[UUID] = {o.id for o in model.objects} - interfaces
    contracts: set[UUID] = {
        r.semantics.interface_id
        for r in model.relationships
        if r.kind == RelationshipKind.INTERACTION and r.semantics.interface_id is not None
    }
    return (
        interfaces == contracts
        and object_ids == set(model.selected_object_ids) - interfaces
        and object_ids == set(model.scope.selected_object_ids) - interfaces
        and object_ids == {node.object_id for node in view.nodes} - interfaces
        and {r.id for r in model.relationships} == {edge.relationship_id for edge in view.edges}
    )


def require_replaceable(model: ArchitectureModel) -> None:
    """Only one complete generated logical view may be rebuilt, never a partial catalogue."""
    # Uploaded catalogue attributes are user-controlled. A first design also
    # requires both projections, so an origin marker alone cannot authorize it.
    kinds: set[RelationshipKind] = {r.kind for r in model.relationships}
    if kinds != {RelationshipKind.INTERACTION, RelationshipKind.DATA_FLOW}:
        raise ProposalBaseChanged()
    if not _complete_logical_view(model) or not all(_has_design_origin(o) for o in model.objects):
        raise ProposalBaseChanged()
    items: tuple[ArchitectureObject | Relationship | Decision, ...] = (
        *model.objects,
        *model.relationships,
        *model.decisions,
    )
    for item in items:
        if item.provenance.kind not in {"ai", "manual"} or item.approval.status in {
            ApprovalStatus.APPROVED,
            ApprovalStatus.PENDING,
        }:
            raise ProposalBaseChanged()


def require_design_target(model: ArchitectureModel, *, replace_existing: bool) -> None:
    if replace_existing:
        require_replaceable(model)
    elif any((model.objects, model.views, model.relationships, model.folders)):
        raise ProposalBaseChanged()


def _purpose(item: ArchitectureObject | Relationship) -> str:
    for attribute in item.attributes:
        if attribute.name in {"responsibility", "description", "purpose"} and isinstance(
            attribute.value, str
        ):
            return attribute.value
    return item.provenance.basis[0] if item.provenance.basis else ""


def _transport(item: Relationship, model: ArchitectureModel) -> PreviousTransport | None:
    if item.kind != RelationshipKind.INTERACTION:
        return None
    call: InteractionRow = interaction_row(item, model)
    settings: PreviousTransport = PreviousTransport(
        endpoint=call.interface.name if call.interface else None,
        protocol=call.protocol,
        port=call.port,
        security=call.security,
        mode=call.mode,
    )
    return settings if settings.contract else None


def _previous_link(
    item: Relationship, model: ArchitectureModel, names: dict[UUID, str], calls: dict[UUID, str]
) -> PreviousItem:
    transport: PreviousTransport | None = _transport(item, model)
    return PreviousItem(
        name=item.name,
        kind=item.kind.value,
        purpose=_purpose(item),
        source=names[item.source_id],
        target=names[item.target_id],
        data=tuple(names[d] for d in item.semantics.data_ids),
        contract=transport.contract if transport else (),
        transport=transport,
        call=calls[item.semantics.interaction_id] if item.semantics.interaction_id else None,
        access=item.semantics.access_mode.value
        if item.kind == RelationshipKind.DATA_FLOW
        else None,
    )


def previous_design(
    model: ArchitectureModel,
    instruction: str,
    source: Literal["proposal", "draft"],
    *,
    replaces_draft: bool = False,
) -> PriorDesign:
    # Keep evidence and aliases exclusive to the active analysis. The older design is
    # reference material, never a way to resurrect superseded sources or decisions.
    names: dict[UUID, str] = {o.id: o.name for o in model.objects}
    calls: dict[UUID, str] = {
        link.id: link.name
        for link in model.relationships
        if link.kind == RelationshipKind.INTERACTION
    }
    return PriorDesign(
        source=source,
        replaces_draft=source == "draft" or replaces_draft,
        instruction=instruction,
        objects=tuple(
            PreviousItem(
                name=o.name,
                kind=o.kind.value,
                purpose=_purpose(o),
                owner=names[o.owner_id] if o.kind == ObjectKind.DATA and o.owner_id else None,
                storage=names[o.storage_id] if o.storage_id else None,
            )
            for o in model.objects
            if o.kind != ObjectKind.INTERFACE
        ),
        links=tuple(_previous_link(r, model, names, calls) for r in model.relationships),
        decisions=tuple(d.proposal for d in model.decisions),
        alternatives=tuple(d.alternative for d in model.decisions),
    )


def replaced_draft(model: ArchitectureModel, previous: PriorDesign | None) -> PriorDesign | None:
    # A correction may already have omitted manual settings. Keep the saved
    # draft visible alongside the last proposal without changing the AI's input.
    if previous and previous.replaces_draft and previous.source == "proposal":
        return previous_design(model, "Сохранённая архитектура", "draft")
    return None


def _matches_replaced_draft(saved: PriorDesign | None, expected: PriorDesign | None) -> bool:
    if saved == expected:
        return True
    if saved is None or expected is None:
        return False
    # Older comparisons encoded only the ordered contract values. They must
    # still match every stored value on the same directed relationship.
    if any(item.transport for item in saved.links):
        return False
    legacy: tuple[PreviousItem, ...] = tuple(
        item.model_copy(update={"transport": None}) for item in expected.links
    )
    return saved == expected.model_copy(update={"links": legacy})


def validate_review_basis(
    model: ArchitectureModel, command: StartFirstDesign, basis: FirstDesignBasis
) -> None:
    snapshot: AnalysisSnapshot | None = model.analysis
    if snapshot is None or (basis.run_id, basis.cycle, basis.resume_version, basis.digest) != (
        snapshot.run_id,
        snapshot.cycle,
        snapshot.resume_version,
        snapshot.digest,
    ):
        raise ValueError("Reviewed analysis changed")
    previous: PriorDesign | None = basis.previous
    if command.replace_existing != bool(previous and previous.replaces_draft):
        raise ValueError("Reviewed replacement target changed")
    if command.change and (
        not previous
        or previous.source != "proposal"
        or previous.instruction != command.change.instruction
    ):
        raise ValueError("Reviewed instruction changed")
    # Unlike previous, this comparison is not part of the generation manifest.
    if not _matches_replaced_draft(basis.replaced_draft, replaced_draft(model, previous)):
        raise ValueError("Reviewed draft comparison changed")
