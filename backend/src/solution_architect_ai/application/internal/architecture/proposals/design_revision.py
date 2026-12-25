"""Derive a comparison from a verified proposal or draft, independently of the active BRD."""

from typing import Literal
from uuid import UUID

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    interaction_row,
)
from solution_architect_ai.application.models.inbound.data_models import InteractionRow
from solution_architect_ai.application.models.inbound.first_design import PreviousItem, PriorDesign
from solution_architect_ai.domain.architecture.common import ApprovalStatus
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    ObjectKind,
    Relationship,
    RelationshipKind,
)


def _has_design_origin(item: ArchitectureObject) -> bool:
    return any(attribute.name == "design_origin" for attribute in item.attributes)


def require_replaceable(model: ArchitectureModel) -> None:
    """Only one complete generated logical view may be rebuilt, never a partial catalogue."""
    if not model.objects or len(model.views) != 1 or len(model.folders) != 1:
        raise ProposalBaseChanged()
    if model.views[0].viewpoint != "logical" or model.views[0].references or model.views[0].groups:
        raise ProposalBaseChanged()
    # A call owns its transport interface. The interface is part of the catalogue
    # but has no separate node in a logical view.
    interfaces: set[UUID] = {o.id for o in model.objects if o.kind == ObjectKind.INTERFACE}
    object_ids: set[UUID] = {o.id for o in model.objects} - interfaces
    if not interfaces.issubset({r.semantics.interface_id for r in model.relationships}) or not all(
        _has_design_origin(o) for o in model.objects
    ):
        raise ProposalBaseChanged()
    if (
        object_ids != set(model.selected_object_ids) - interfaces
        or object_ids != {n.object_id for n in model.views[0].nodes} - interfaces
        or {r.id for r in model.relationships} != {e.relationship_id for e in model.views[0].edges}
    ):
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


def _purpose(item: ArchitectureObject | Relationship) -> str:
    for attribute in item.attributes:
        if attribute.name in {"responsibility", "description", "purpose"} and isinstance(
            attribute.value, str
        ):
            return attribute.value
    return item.provenance.basis[0] if item.provenance.basis else ""


def _contract(item: Relationship, model: ArchitectureModel) -> tuple[str, ...]:
    if item.kind != RelationshipKind.INTERACTION:
        return ()
    call: InteractionRow = interaction_row(item, model)
    values: tuple[str | None, ...] = (
        call.interface.name if call.interface else None,
        call.protocol,
        call.port,
        call.security,
        call.mode,
    )
    return tuple(v for v in values if v)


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
        links=tuple(
            PreviousItem(
                name=r.name,
                kind=r.kind.value,
                purpose=_purpose(r),
                source=names[r.source_id],
                target=names[r.target_id],
                data=tuple(names[d] for d in r.semantics.data_ids),
                contract=_contract(r, model),
                call=calls[r.semantics.interaction_id] if r.semantics.interaction_id else None,
                access=r.semantics.access_mode.value
                if r.kind == RelationshipKind.DATA_FLOW
                else None,
            )
            for r in model.relationships
        ),
        decisions=tuple(d.proposal for d in model.decisions),
        alternatives=tuple(d.alternative for d in model.decisions),
    )
