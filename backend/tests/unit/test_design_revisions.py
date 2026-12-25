from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.initial.candidate import logical_view
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
    require_replaceable,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignChange,
    PreviousItem,
    PriorDesign,
)
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    Provenance,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
    SubjectKind,
    SubjectRef,
    TaskArchitectureScope,
    View,
    ViewFolder,
)


def logical_draft() -> ArchitectureModel:
    base: ArchitectureModel = pinned_boundary_model(uuid4())
    assert base.analysis
    ai: Provenance = Provenance("ai", "ArchitectureDesignAgent")
    manual: Provenance = Provenance("manual", "Architect")
    origin: Attribute = Attribute("design_origin", "proposed_new")
    gateway: ArchitectureObject = ArchitectureObject(
        uuid4(), "Portal", ObjectKind.SYSTEM, ai, (origin, Attribute("responsibility", "Accept"))
    )
    ledger: ArchitectureObject = ArchitectureObject(
        uuid4(), "Ledger", ObjectKind.COMPONENT, ai, (origin,), owner_id=gateway.id
    )
    data: ArchitectureObject = ArchitectureObject(
        uuid4(), "Order", ObjectKind.DATA, ai, (origin,), owner_id=gateway.id, storage_id=ledger.id
    )
    endpoint: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "POST /orders",
        ObjectKind.INTERFACE,
        manual,
        (
            origin,
            Attribute("protocol", "HTTPS"),
            Attribute("port", "9443"),
            Attribute("security", "mTLS"),
        ),
        owner_id=ledger.id,
    )
    call: Relationship = Relationship(
        uuid4(),
        "Register",
        RelationshipKind.INTERACTION,
        gateway.id,
        ledger.id,
        manual,
        RelationshipSemantics(interface_id=endpoint.id),
        (Attribute("purpose", "Store order"), Attribute("mode", "sync")),
    )
    flow: Relationship = Relationship(
        uuid4(),
        "Order transfer",
        RelationshipKind.DATA_FLOW,
        gateway.id,
        ledger.id,
        ai,
        RelationshipSemantics(
            data_ids=(data.id,), interaction_id=call.id, access_mode=AccessMode.WRITE
        ),
    )
    decision: Decision = Decision(
        uuid4(),
        "Use mutual authentication",
        "Public endpoint",
        manual,
        status=DecisionStatus.ACCEPTED,
        subject_refs=(SubjectRef(SubjectKind.RELATIONSHIP, call.id),),
    )
    folder: ViewFolder = ViewFolder(uuid4(), "Logical views")
    view: View = logical_view(uuid4(), folder.id, "Orders", (gateway, ledger, data), (call, flow))
    selection: tuple[UUID, ...] = (gateway.id, ledger.id, data.id)
    return replace(
        base,
        objects=(gateway, ledger, data, endpoint),
        relationships=(call, flow),
        decisions=(decision,),
        selected_object_ids=selection,
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
        scope=TaskArchitectureScope(uuid4(), "Orders", selected_object_ids=selection),
        analysis=replace(base.analysis, completed_at=datetime.now(UTC)),
    )


def test_rebuild_exposes_manual_settings_with_their_names_and_the_correct_call() -> None:
    model: ArchitectureModel = logical_draft()
    require_replaceable(model)
    prior: PriorDesign = previous_design(model, "Use BRD 2", "draft")
    call: PreviousItem
    flow: PreviousItem
    call, flow = prior.links
    assert call.name == "Register"
    assert (call.source, call.target) == ("Portal", "Ledger")
    assert call.contract == ("POST /orders", "HTTPS", "9443", "mTLS", "sync")
    assert call.transport is not None
    assert call.transport.model_dump() == {
        "endpoint": "POST /orders",
        "protocol": "HTTPS",
        "port": "9443",
        "security": "mTLS",
        "mode": "sync",
    }
    assert flow.transport is None
    assert (flow.name, flow.call, flow.access, flow.data) == (
        "Order transfer",
        "Register",
        "write",
        ("Order",),
    )
    assert tuple((item.name, item.owner, item.storage) for item in prior.objects) == (
        ("Portal", None, None),
        ("Ledger", None, None),
        ("Order", "Portal", "Ledger"),
    )
    assert prior.decisions == ("Use mutual authentication",)
    assert prior.alternatives == ("Public endpoint",)


def test_legacy_comparison_preserves_the_original_manifest_shape() -> None:
    legacy: str = (
        '{"name":"Register","kind":"interaction","purpose":"Store order","source":"Portal",'
        '"target":"Ledger","data":[],"contract":["TLS"]}'
    )
    assert PreviousItem.model_validate_json(legacy).model_dump_json() == legacy


def test_revision_preserves_grounding_but_distinguishes_advice_from_evidence() -> None:
    model: ArchitectureModel = pinned_boundary_model(uuid4())
    assert model.analysis
    model = replace(model, analysis=replace(model.analysis, completed_at=datetime.now(UTC)))
    before: FirstDesignContext = first_context(model)
    previous: PriorDesign = previous_design(model, "Перенести кэш на экран", "proposal")
    revised: FirstDesignContext = first_context(model, previous=previous)
    assert before.grounds == revised.grounds
    assert before.input_digest != revised.input_digest
    assert previous.instruction in revised.manifest_json
    assert previous.instruction not in before.manifest_json
    assert len(previous.objects) == len(model.objects)
    assert len(previous.links) == len(model.relationships)


def test_no_replacement_of_imported_catalogue() -> None:
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(pinned_boundary_model(uuid4()))


def test_revision_requires_an_identifiable_parent_and_nonempty_comment() -> None:
    parent: UUID = uuid4()
    with pytest.raises(ValidationError) as rejected:
        DesignChange(parent_id=parent, review_digest="a" * 64, instruction="   ")
    assert rejected.value.errors()[0]["loc"] == ("instruction",)
