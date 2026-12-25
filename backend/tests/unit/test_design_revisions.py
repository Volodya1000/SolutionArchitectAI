from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.initial.candidate import (
    initial_preview,
    logical_view,
)
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
    require_design_target,
    require_replaceable,
)
from solution_architect_ai.application.internal.architecture.proposals.first_design_review import (
    DesignDiscussion,
    first_record,
    first_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_runtime import (
    ProposalRuntime,
)
from solution_architect_ai.application.internal.architecture.serialization import digest_text
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
    FirstDesignResponse,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignChange,
    FirstDesign,
    FirstDesignBasis,
    FirstReview,
    PreviousItem,
    PriorDesign,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalRequirement
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    Approval,
    ApprovalStatus,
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
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.fake_llm.initial import initial_answer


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
    model: ArchitectureModel = logical_draft()
    before: FirstDesignContext = first_context(model)
    previous: PriorDesign = previous_design(model, "Перенести кэш на экран", "proposal")
    revised: FirstDesignContext = first_context(model, previous=previous)
    assert before.grounds == revised.grounds
    assert before.input_digest != revised.input_digest
    assert previous.instruction in revised.manifest_json
    assert previous.instruction not in before.manifest_json
    assert tuple(item.name for item in previous.objects) == ("Portal", "Ledger", "Order")
    assert tuple(item.name for item in previous.links) == ("Register", "Order transfer")


def test_initial_design_requires_explicit_replacement_of_a_complete_model() -> None:
    draft: ArchitectureModel = logical_draft()
    with pytest.raises(ProposalBaseChanged):
        require_design_target(draft, replace_existing=False)
    require_design_target(draft, replace_existing=True)


@pytest.mark.parametrize("status", [ApprovalStatus.APPROVED, ApprovalStatus.PENDING])
def test_a_reviewed_decision_protects_an_otherwise_replaceable_model(
    status: ApprovalStatus,
) -> None:
    draft: ArchitectureModel = logical_draft()
    protected: Decision = replace(draft.decisions[0], approval=Approval(status))
    with pytest.raises(ProposalBaseChanged):
        require_design_target(replace(draft, decisions=(protected,)), replace_existing=True)


def test_no_replacement_of_imported_catalogue() -> None:
    draft: ArchitectureModel = logical_draft()
    # An imported catalogue can carry arbitrary attributes, including design_origin.
    uploaded: ArchitectureModel = replace(
        draft,
        objects=tuple(o for o in draft.objects if o.kind != ObjectKind.INTERFACE),
        relationships=(),
        decisions=(),
        views=(replace(draft.views[0], edges=()),),
    )
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(uploaded)


def test_no_replacement_of_a_partial_task_scope_even_when_the_view_is_complete() -> None:
    draft: ArchitectureModel = logical_draft()
    assert draft.scope
    partial: TaskArchitectureScope = replace(
        draft.scope, selected_object_ids=draft.scope.selected_object_ids[1:]
    )
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(replace(draft, scope=partial))


def test_interface_attached_only_to_a_flow_is_not_a_reviewable_call_contract() -> None:
    draft: ArchitectureModel = logical_draft()
    call: Relationship
    flow: Relationship
    call, flow = draft.relationships
    hidden: ArchitectureModel = replace(
        draft,
        relationships=(
            replace(call, semantics=RelationshipSemantics()),
            replace(
                flow, semantics=replace(flow.semantics, interface_id=call.semantics.interface_id)
            ),
        ),
    )
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(hidden)


def test_an_unknown_origin_does_not_turn_manual_data_into_generated_items() -> None:
    draft: ArchitectureModel = logical_draft()
    gateway: ArchitectureObject = replace(
        draft.objects[0], attributes=(Attribute("design_origin", "imported"),)
    )
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(replace(draft, objects=(gateway, *draft.objects[1:])))


def alternative_discussion(draft: ArchitectureModel, change: DesignChange) -> DesignDiscussion:
    assert draft.scope
    # The previous variant omitted the architect's transport settings.
    parent: ArchitectureModel = replace(
        draft,
        objects=draft.objects[:-1],
        relationships=(
            replace(draft.relationships[0], semantics=RelationshipSemantics(), attributes=()),
            draft.relationships[1],
        ),
    )
    previous: PriorDesign = previous_design(
        parent, change.instruction, "proposal", replaces_draft=True
    )
    actor: ActorContext = ActorContext.local(draft.scope.task_id)
    return DesignDiscussion(actor, uuid4(), previous=previous)


def reviewed_alternative() -> tuple[ProposalRecord, VerifiedProposalBase]:
    draft: ArchitectureModel = logical_draft()
    assert draft.analysis
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    head: str = "a" * 40
    digest: str = digest_text(codec.encode(draft))
    pins: ProposalBasePins = ProposalBasePins(
        3, digest, head, head, head, head, head, draft.analysis.requirement_refs
    )
    base: VerifiedProposalBase = VerifiedProposalBase(draft, pins)
    change: DesignChange = DesignChange(
        parent_id=uuid4(), review_digest="d" * 64, instruction="Restore the endpoint"
    )
    command: StartFirstDesign = StartFirstDesign(
        design_scope="initial_architecture",
        operation_id=uuid4(),
        expected_version=3,
        expected_digest=digest,
        expected_base_head=head,
        expected_observed_head=head,
        analysis_digest=draft.analysis.digest,
        confirm_evidence=True,
        replace_existing=True,
        change=change,
    )
    discussion: DesignDiscussion = alternative_discussion(draft, change)
    runtime: ProposalRuntime = Mock(
        spec=ProposalRuntime,
        profile=ModelProfile("offline", StructuredMode.JSON_TEXT, 8192, 2048),
        profile_json="{}",
        deadline_seconds=30,
    )
    record: ProposalRecord
    context: FirstDesignContext
    record, context = first_record(discussion, command, base, runtime, codec=codec)
    design: FirstDesign | FirstDesignQuestion = FirstDesignResponse.model_validate(
        initial_answer()
    ).unpack()
    assert isinstance(design, FirstDesign)
    review: FirstReview = FirstReview(
        design=design.model_copy(update={"assumptions": ()}),
        author_id=discussion.actor.id,
        edited=(),
        selection=None,
    )
    preview: DesignPreview = initial_preview(context, record.view, review, codec)
    assert preview.status == "ready", preview.diagnostics
    assert preview.candidate
    return replace(
        record.with_view(first_view(record, context, review, preview)),
        candidate_json=codec.encode(preview.candidate),
        response_json=review.model_dump_json(),
    ), base


def test_an_alternative_must_retain_the_actual_draft_it_will_replace() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = reviewed_alternative()
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    basis: FirstDesignBasis | ProposalRequirement = record.view.requirement
    assert isinstance(basis, FirstDesignBasis)
    assert basis.previous
    assert not basis.previous.links[0].contract
    assert basis.replaced_draft
    assert basis.replaced_draft.links[0].transport
    assert basis.replaced_draft.links[0].transport.port == "9443"
    assert codec.encode(validated_candidate(record, base, codec)) == record.candidate_json
    changed: dict[str, object]
    changes: tuple[dict[str, object], ...] = (
        {"replaced_draft": None},
        {"replaced_draft": basis.replaced_draft.model_copy(update={"links": ()})},
        {"run_id": uuid4()},
    )
    for changed in changes:
        altered: FirstDesignBasis = basis.model_copy(update=changed)
        corrupt: ProposalRecord = record.with_view(
            record.view.model_copy(update={"requirement": altered})
        )
        with pytest.raises(ArchitectureFailure) as rejected:
            validated_candidate(corrupt, base, codec)
        assert rejected.value.code == "proposal_review_conflict"


def test_a_legacy_draft_comparison_must_still_match_the_reviewed_transport_values() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = reviewed_alternative()
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    basis: FirstDesignBasis | ProposalRequirement = record.view.requirement
    assert isinstance(basis, FirstDesignBasis)
    assert basis.replaced_draft
    call: PreviousItem
    flow: PreviousItem
    call, flow = basis.replaced_draft.links
    legacy_call: PreviousItem = call.model_copy(update={"transport": None})
    original: PriorDesign = basis.replaced_draft.model_copy(update={"links": (legacy_call, flow)})
    legacy: FirstDesignBasis = basis.model_copy(update={"replaced_draft": original})
    restored: ProposalRecord = record.with_view(
        record.view.model_copy(update={"requirement": legacy})
    )
    assert codec.encode(validated_candidate(restored, base, codec)) == record.candidate_json
    missing: PreviousItem = legacy_call.model_copy(update={"contract": ()})
    altered: PriorDesign = original.model_copy(update={"links": (missing, flow)})
    invalid: FirstDesignBasis = basis.model_copy(update={"replaced_draft": altered})
    with pytest.raises(ArchitectureFailure) as rejected:
        validated_candidate(
            record.with_view(record.view.model_copy(update={"requirement": invalid})), base, codec
        )
    assert rejected.value.code == "proposal_review_conflict"


def test_revision_requires_an_identifiable_parent_and_nonempty_comment() -> None:
    parent: UUID = uuid4()
    with pytest.raises(ValidationError) as rejected:
        DesignChange(parent_id=parent, review_digest="a" * 64, instruction="   ")
    assert rejected.value.errors()[0]["loc"] == ("instruction",)
