from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.data_flows import DAILY_FLOW, REFERENCE, REFERENCE_FLOW, data_record
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalBaseChanged,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.dialogue.amend import (
    amend,
    amended_review,
    review_plan,
)
from solution_architect_ai.application.internal.architecture.dialogue.candidate import (
    dialogue_preview,
    explanation_text,
)
from solution_architect_ai.application.internal.architecture.dialogue.connection_edit import (
    manual_connection_review,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import (
    DialogueContext,
    dialogue_context,
)
from solution_architect_ai.application.internal.architecture.dialogue.impact import reviewed_deltas
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    model_interactions,
)
from solution_architect_ai.application.internal.architecture.workspace.model_workspace import (
    projected_model,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.dialogue import (
    Change,
    DialogueResponse,
    DialogueReview,
    Explanation,
    FlowEdit,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.data_models import InteractionRow
from solution_architect_ai.application.models.inbound.diagram_models import (
    DraftDiagramSource,
    ModelSelection,
)
from solution_architect_ai.application.models.inbound.first_design import (
    ConnectionDetails,
    DesignCall,
    DesignItem,
    DialogueAdjustment,
    DialogueEdit,
    DialoguePlan,
    StartDialogue,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalDelta
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def basis() -> DialogueContext:
    model: ArchitectureModel = data_record()[1].model
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        uuid4(),
        0,
        0,
        "a" * 64,
        (EntityRevision(model.requirements[0].id, 1),),
        sources=model.requirements[0].evidence,
        completed_at=datetime.now(UTC),
    )
    model = replace(model, analysis=snapshot)
    command: StartDialogue = StartDialogue(
        design_scope="architecture_dialogue",
        operation_id=uuid4(),
        expected_version=2,
        expected_digest="b" * 64,
        analysis_digest=snapshot.digest,
        expected_base_head="c" * 40,
        expected_observed_head="c" * 40,
        view_id=model.views[0].id,
        subject_id=REFERENCE_FLOW,
        projection="data",
        intent="change",
        request_text="Show when the directory is ready",
        confirm_evidence=True,
    )
    return dialogue_context(model, command, None)


def change(context: DialogueContext) -> Change:
    flow: Relationship = next(r for r in context.model.relationships if r.id == REFERENCE_FLOW)
    source: str = context.keys[flow.source_id]
    target: str = context.keys[flow.target_id]
    return Change(
        tag="change",
        rationale="Fetch before processing",
        alternative="Load a staged copy",
        consequences="Requires storage",
        assumptions=(),
        unknowns=("Capacity",),
        participants=(),
        datasets=(),
        calls=(
            DesignCall(
                key="new_lookup",
                name="Fetch",
                caller=target,
                target=source,
                purpose="Look up records",
                refs=("R1",),
            ),
        ),
        flows=(
            FlowEdit(
                key=context.keys[flow.id],
                name="Response",
                source=source,
                target=target,
                data=(context.keys[REFERENCE],),
                call="new_lookup",
                access="read",
                purpose="Delivery",
                readiness="Before processing",
                refs=("R1",),
            ),
        ),
    )


def editable_call() -> DialogueContext:
    context: DialogueContext = basis()
    preview: DesignPreview = dialogue_preview(
        context, DialogueResponse(result=change(context)), uuid4(), JsonArchitectureCodec()
    )
    model: ArchitectureModel | None = preview.candidate
    assert model
    call: Relationship = next(
        item for item in model.relationships if item.kind == RelationshipKind.INTERACTION
    )
    command: StartDialogue = context.command.model_copy(
        update={
            "operation_id": uuid4(),
            "subject_id": call.id,
            "projection": "interactions",
            "request_text": "Подключение к справочнику по защищённому каналу",
            "connection_edit": ConnectionDetails(
                endpoint="GET /lookup",
                protocol="HTTPS",
                port=8443,
                security="mTLS",
                mode="Синхронный",
            ),
        }
    )
    return dialogue_context(model, command, None)


def test_manual_review_is_reproducible_and_populates_the_matrix_only_in_the_candidate() -> None:
    context: DialogueContext = editable_call()
    author: UUID = uuid4()
    review: DialogueReview = manual_connection_review(context, author)
    namespace: UUID = uuid4()
    preview: DesignPreview = dialogue_preview(context, review, namespace, JsonArchitectureCodec())
    assert preview.status == "ready", preview.diagnostics
    assert preview == dialogue_preview(
        context,
        DialogueReview.model_validate_json(review.model_dump_json()),
        namespace,
        JsonArchitectureCodec(),
    )
    model: ArchitectureModel | None = preview.candidate
    assert model
    assert preview.candidate_digest
    original: Relationship = next(
        r for r in context.model.relationships if r.id == context.command.subject_id
    )
    assert original.semantics.interface_id is None
    draft: DraftDiagramSource = DraftDiagramSource(version=3, digest=preview.candidate_digest)
    row: InteractionRow = next(
        r
        for r in model_interactions(model, draft, uuid4(), draft.digest, "Тест").interactions
        if r.id == original.id
    )
    assert row.interface
    assert row.interface.owner
    assert (row.interface.name, row.interface.owner.id) == ("GET /lookup", original.target_id)
    assert (row.protocol, row.port, row.security, row.mode) == (
        "HTTPS",
        "8443",
        "mTLS",
        "Синхронный",
    )
    assert row.revision == original.revision + 1
    assert tuple(f.id for f in row.flows) == (REFERENCE_FLOW,)
    assert review.authors == {context.keys[original.id]: author}
    diff: tuple[ProposalDelta, ...] = reviewed_deltas(context.model, preview, transport=True)
    assert any(d.subject and "Порт · 8443" in d.subject.after for d in diff)


def test_shared_contract_is_forked_only_for_the_edited_call() -> None:
    context: DialogueContext = editable_call()
    review: DialogueReview = manual_connection_review(context, uuid4())
    model: ArchitectureModel | None = dialogue_preview(
        context, review, uuid4(), JsonArchitectureCodec()
    ).candidate
    assert model
    original: Relationship = next(
        r for r in model.relationships if r.id == context.command.subject_id
    )
    sibling: Relationship = replace(original, id=uuid4(), name="Другой вызов")
    shared: ArchitectureModel = replace(model, relationships=(*model.relationships, sibling))
    command: StartDialogue = context.command.model_copy(
        update={"operation_id": uuid4(), "connection_edit": ConnectionDetails(port=9443)}
    )
    edit: DialogueContext = dialogue_context(shared, command, None)
    preview: DesignPreview = dialogue_preview(
        edit, manual_connection_review(edit, uuid4()), uuid4(), JsonArchitectureCodec()
    )
    assert preview.status == "ready", preview.diagnostics
    assert preview.candidate
    assert preview.candidate_digest
    draft: DraftDiagramSource = DraftDiagramSource(version=4, digest=preview.candidate_digest)
    rows: dict[UUID, InteractionRow] = {
        r.id: r
        for r in model_interactions(
            preview.candidate, draft, uuid4(), draft.digest, "Тест"
        ).interactions
    }
    untouched: InteractionRow = rows[sibling.id]
    edited: InteractionRow = rows[original.id]
    assert untouched.interface
    assert edited.interface
    assert untouched.interface.id == original.semantics.interface_id
    assert edited.interface.id != original.semantics.interface_id
    assert (rows[sibling.id].port, rows[original.id].port) == ("8443", "9443")
    assert rows[original.id].security == rows[sibling.id].security == "mTLS"
    assert rows[original.id].mode == rows[sibling.id].mode == "Синхронный"


@pytest.mark.parametrize(
    "values", [{}, {"port": 0}, {"port": 65536}, {"port": "443"}, {"protocol": "  "}]
)
def test_invalid_manual_settings(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ConnectionDetails.model_validate(values)


@pytest.mark.parametrize("code", [*range(32), 127])
def test_connection_rejects_embedded_control_characters(code: int) -> None:
    with pytest.raises(ValidationError, match="security"):
        ConnectionDetails(security=f"TLS{chr(code)}1.3")


def test_connection_accepts_international_method_names() -> None:
    assert ConnectionDetails(endpoint="GET /залы/🗺 ~").endpoint == "GET /залы/🗺 ~"


def test_connection_edit_cannot_target_an_object_or_explanation() -> None:
    context: DialogueContext = editable_call()
    with pytest.raises(ProposalBaseChanged):
        dialogue_context(
            context.model, context.command.model_copy(update={"subject_id": REFERENCE}), None
        )
    with pytest.raises(ValidationError):
        context.command.model_copy(update={"intent": "explain"})


def test_explanation_has_no_candidate_or_write() -> None:
    context: DialogueContext = basis()
    context = dialogue_context(
        context.model, context.command.model_copy(update={"intent": "explain"}), None
    )
    response: DialogueResponse = DialogueResponse(
        result=Explanation(
            tag="explain",
            answer="Based on processing",
            limitation="Requires measurement",
            refs=("R1",),
        )
    )
    preview: DesignPreview = dialogue_preview(context, response, uuid4(), JsonArchitectureCodec())
    assert (preview.candidate, preview.diff, preview.candidate_digest) == (None, (), None)
    grounded: Explanation = Explanation(
        tag="explain", answer="See R1", limitation="Measure it", refs=("R1",)
    )
    assert "R1" not in explanation_text(context, grounded)
    with pytest.raises(EvidenceValidationFailure, match="participant names"):
        dialogue_preview(
            context,
            DialogueResponse(
                result=Explanation(
                    tag="explain",
                    answer="Depends on (o9999)",
                    limitation="Needs verification",
                    refs=("R1",),
                )
            ),
            uuid4(),
            JsonArchitectureCodec(),
        )
    with pytest.raises(EvidenceValidationFailure, match="intent"):
        dialogue_preview(
            context, DialogueResponse(result=change(context)), uuid4(), JsonArchitectureCodec()
        )


def test_one_review_pins_the_call_and_reverse_data_to_the_same_ids() -> None:
    context: DialogueContext = basis()
    namespace: UUID = uuid4()
    response: DialogueResponse = DialogueResponse(result=change(context))
    preview: DesignPreview = dialogue_preview(context, response, namespace, JsonArchitectureCodec())
    assert preview.status == "ready", preview.diagnostics
    assert preview == dialogue_preview(context, response, namespace, JsonArchitectureCodec())
    model: ArchitectureModel | None = preview.candidate
    assert model
    assert model.objects == context.model.objects
    links: dict[UUID, Relationship] = {r.id: r for r in model.relationships}
    assert len(links) == len(model.relationships) == 3
    assert links[DAILY_FLOW] == next(r for r in context.model.relationships if r.id == DAILY_FLOW)
    flow: Relationship = links[REFERENCE_FLOW]
    assert flow.semantics.interaction_id
    assert flow.semantics.data_ids == (REFERENCE,)
    call: Relationship = links[flow.semantics.interaction_id]
    assert (call.source_id, call.target_id) == (flow.target_id, flow.source_id)
    draft: DraftDiagramSource = DraftDiagramSource(version=3, digest=preview.candidate_digest or "")
    data: ModelSelection = ModelSelection(
        source=draft, view_id=context.command.view_id, projection="data"
    )
    assert {e.relationship_id for e in projected_model(model, data).views[0].edges} == {
        DAILY_FLOW,
        REFERENCE_FLOW,
    }
    interactions: ModelSelection = ModelSelection(
        source=draft, view_id=data.view_id, projection="interactions"
    )
    assert [e.relationship_id for e in projected_model(model, interactions).views[0].edges] == [
        call.id
    ]
    deltas: tuple[ProposalDelta, ...] = reviewed_deltas(context.model, preview)
    assert {d.subject.projection for d in deltas if d.subject} == {"data", "interactions"}
    assert any(
        d.subject
        and d.subject.before
        and "Directory delivery" in d.subject.before
        and "Before processing" in d.subject.after
        for d in deltas
    )


def test_rejects_forged_subject_and_invalid_half_of_combined_change() -> None:
    context: DialogueContext = basis()
    with pytest.raises(ProposalBaseChanged):
        dialogue_context(
            context.model, context.command.model_copy(update={"subject_id": uuid4()}), None
        )
    patch: Change = change(context)
    for invalid in ({"call": "missing"}, {"refs": ["R999"]}, {"data": ["new_missing"]}):
        modified: FlowEdit = patch.flows[0].model_copy(update=invalid)
        with pytest.raises(EvidenceValidationFailure):
            dialogue_preview(
                context,
                DialogueResponse(result=patch.model_copy(update={"flows": [modified]})),
                uuid4(),
                JsonArchitectureCodec(),
            )


def test_explanation_uses_manifest_keys_instead_of_document_codes() -> None:
    with pytest.raises(ValidationError, match="refs"):
        DialogueResponse.model_validate_json(
            '{"result":{"tag":"explain","answer":"From the BRD","limitation":"Check","refs":["ARCH-02"]}}'
        )


def test_architect_amends_one_review_without_merging_other_variants() -> None:
    context: DialogueContext = basis()
    original: Change = change(context)
    form: DialoguePlan = review_plan(context, original)
    chosen: DialogueAdjustment = DialogueAdjustment(
        review_digest="e" * 64,
        rationale="Chosen",
        alternative="Separate import",
        consequences="Coordination",
        assumptions=(),
        unknowns=("Schedule",),
        edits=tuple(
            DialogueEdit(
                key=i.key,
                purpose="Revised",
                refs=i.refs,
                message="Reply" if i.key == original.flows[0].key else None,
            )
            for i in form.items
            if i.included
        ),
    )
    result: Change = amend(context, original, chosen)
    assert original.flows[0].purpose == "Delivery"
    assert result.flows[0].purpose == "Revised"
    assert result.datasets[-1].name == "Reply"
    assert result.datasets[-1].storage is None
    assert result.flows[0].call == original.calls[0].key
    with pytest.raises(ProposalFailure):
        amend(
            context,
            original,
            chosen.model_copy(
                update={"edits": (chosen.edits[0].model_copy(update={"key": "fake"}),)}
            ),
        )


def test_manual_authorship_survives_review_with_unchanged_ai_call() -> None:
    context: DialogueContext = basis()
    patch: Change = change(context)
    flow: FlowEdit = patch.flows[0]
    participant: DesignItem = DesignItem(
        key=flow.source,
        name=next(o.name for o in context.model.objects if context.keys[o.id] == flow.source),
        purpose="Provide records",
        refs=("R1",),
    )
    original: Change = patch.model_copy(update={"participants": (participant,)})
    form: DialogueAdjustment = DialogueAdjustment(
        review_digest="f" * 64,
        rationale="Check delivery",
        alternative="Separate validation",
        consequences=original.consequences,
        assumptions=original.assumptions,
        unknowns=original.unknowns,
        edits=tuple(
            DialogueEdit(
                key=i.key,
                refs=i.refs,
                purpose="Provide verified records" if i == participant else i.purpose,
                message="Verified reply" if i == flow else None,
            )
            for i in original.items()
        ),
    )
    author: UUID = uuid4()
    review: DialogueReview = amended_review(context, DialogueReview(result=original), form, author)
    reply: DialogueReview = DialogueReview.model_validate_json(review.model_dump_json())
    assert isinstance(reply.result, Change)
    unchanged: tuple[DialogueEdit, ...] = tuple(
        DialogueEdit(key=i.key, purpose=i.purpose, refs=i.refs) for i in reply.result.items()
    )
    repeat: DialogueAdjustment = form.model_copy(update={"edits": unchanged})
    assert amended_review(context, reply, repeat, uuid4()) == reply
    model: ArchitectureModel | None = dialogue_preview(
        context, reply, uuid4(), JsonArchitectureCodec()
    ).candidate
    assert model
    link: Relationship = next(r for r in model.relationships if r.id == REFERENCE_FLOW)
    call: Relationship = next(
        r for r in model.relationships if r.id == link.semantics.interaction_id
    )
    assert (call.provenance.kind, call.provenance.author) == ("ai", "ArchitectureDesignAgent")
    assert link.semantics.data_ids != (REFERENCE,)
    for provenance in (
        next(o.provenance for o in model.objects if o.id == link.source_id),
        next(o.provenance for o in model.objects if o.id == link.semantics.data_ids[0]),
        link.provenance,
        model.decisions[-1].provenance,
    ):
        assert (provenance.kind, provenance.author) == ("manual", str(author))
        assert provenance.requirement_refs == call.provenance.requirement_refs != ()
        assert provenance.source_ids == call.provenance.source_ids
