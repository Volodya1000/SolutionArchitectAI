from dataclasses import replace
from enum import StrEnum
from hashlib import sha256
from uuid import UUID, uuid5

import pytest

from backend.test_helpers.design_catalogue import (
    context_fixture,
    identifier,
    model_fixture,
    response_fixture,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignNeedsInput,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Decision,
    DecisionStatus,
    Provenance,
    ViewNode,
)
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    insert_decision,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def test_insert_decision_is_guarded_and_preserves_the_previous_snapshot() -> None:
    base: ArchitectureModel = model_fixture()
    decision: Decision = Decision(
        identifier("decision"),
        "Assign responsibility",
        "Separate loader",
        Provenance("ai", "architecture-design"),
    )
    candidate: ArchitectureModel = insert_decision(base, decision)
    assert not base.decisions
    assert candidate.decisions == (decision,)
    with pytest.raises(ArchitectureCommandError, match="already"):
        insert_decision(candidate, replace(decision, proposal="Overwrite"))
    with pytest.raises(ArchitectureCommandError, match="already"):
        insert_decision(base, replace(decision, id=base.objects[0].id))


def test_preview_reuses_identity_preserves_manual_members_and_has_complete_diff() -> None:
    context: DesignContext = context_fixture()
    result: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "ready"
    assert isinstance(result.status, StrEnum)
    assert result.candidate is not None
    assert not context.model.decisions
    assert result.candidate.objects == context.model.objects
    assert result.candidate.views[0].nodes[:-1] == context.model.views[0].nodes
    assert result.candidate.views[0].nodes[-1].object_id == identifier("component")
    decision: Decision = result.candidate.decisions[0]
    assert decision.id == uuid5(
        identifier("task"), f"component-responsibility/v1/{identifier('req')}"
    )
    assert decision.status == DecisionStatus.ACCEPTED
    assert decision.requirement_refs == (EntityRevision(identifier("req"), 3),)
    assert decision.subject_refs == (SubjectRef(SubjectKind.OBJECT, identifier("component"), 1),)
    assert decision.provenance.kind == "ai"
    assert decision.provenance.source_ids == (context.model.sources[0].id,)
    assert validate_model(result.candidate).valid
    assert result.diff
    assert any(
        item.before is None and item.after and str(decision.id) in item.after
        for item in result.diff
    )
    assert any(
        item.before
        and "Manual label" in item.before
        and item.after
        and "Manual label" in item.after
        for item in result.diff
    )
    assert result.expected_old
    assert (
        result.candidate_digest
        == sha256(JsonArchitectureCodec().encode(result.candidate).encode()).hexdigest()
    )
    assert (
        context.input_digest == "e44b582b3451ff398664f4b9cff7b288f569883b6828a38817a7ad94981e2a6a"
    )
    assert (
        result.review_digest == "5c3c132ed6578fdd8e380818997939c33ba313b2b679f99f1391efbed2eed7cb"
    )


def test_assignment_identity_survives_codec_and_existing_assignment_is_not_rewritten() -> None:
    context: DesignContext = context_fixture()
    first: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert first.candidate is not None
    decoded: ArchitectureModel | None = (
        JsonArchitectureCodec().decode(JsonArchitectureCodec().encode(first.candidate)).model
    )
    assert decoded is not None
    updated: DesignContext = context_fixture(decoded)
    again: DesignPreview = preview(
        updated, response_fixture(updated), identifier("second"), JsonArchitectureCodec()
    )
    assert again.status == "already_accounted"
    assert again.candidate == decoded
    assert not again.diff
    modified: ArchitectureModel = replace(
        decoded,
        decisions=(
            replace(decoded.decisions[0], requirement_refs=(EntityRevision(identifier("req"), 2),)),
        ),
    )
    conflicting: DesignContext = context_fixture(modified)
    assert (
        preview(
            conflicting, response_fixture(conflicting), identifier("third"), JsonArchitectureCodec()
        ).status
        == "conflict"
    )
    contradictory: ArchitectureModel = replace(
        decoded,
        decisions=(
            replace(
                decoded.decisions[0], proposal="No component may be assigned this responsibility."
            ),
        ),
    )
    contradictory_context: DesignContext = context_fixture(contradictory)
    assert (
        preview(
            contradictory_context,
            response_fixture(contradictory_context),
            identifier("contradictory"),
            JsonArchitectureCodec(),
        ).status
        == "conflict"
    )


def test_existing_visual_usage_is_not_duplicated_and_legacy_decision_is_preserved() -> None:
    base: ArchitectureModel = model_fixture()
    legacy: Decision = Decision(
        identifier("legacy"),
        "Past unrelated choice",
        "Other approach",
        Provenance("manual", "architect"),
        status=DecisionStatus.ACCEPTED,
        requirement_refs=(EntityRevision(identifier("req"), 3),),
        subject_refs=(SubjectRef(SubjectKind.REQUIREMENT, identifier("req"), 3),),
    )
    base = replace(
        base,
        decisions=(legacy,),
        views=(
            replace(
                base.views[0],
                nodes=(
                    *base.views[0].nodes,
                    ViewNode(identifier("existing-use"), identifier("component")),
                ),
            ),
        ),
    )
    context: DesignContext = context_fixture(base)
    result: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.candidate is not None
    assert result.candidate.decisions[0] == legacy
    assert result.candidate.views == base.views


def test_needs_input_has_no_candidate_and_no_model_effect() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = DesignResponse(
        result=DesignNeedsInput(
            tag="needs_input",
            question="Who operates the loader?",
            gap="Responsibility is unknown.",
            dependent_decision="Choose the ingestion owner.",
            available_evidence=(),
        )
    )
    result: DesignPreview = preview(
        context, response, identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "needs_input"
    assert result.candidate is None
    assert not result.diff


def test_preallocated_visual_id_collision_cannot_replace_an_existing_visual_record() -> None:
    base: ArchitectureModel = model_fixture()
    visual_id: UUID = uuid5(identifier("proposal"), "visual/component-responsibility/v1")
    base = replace(
        base,
        views=(replace(base.views[0], nodes=(replace(base.views[0].nodes[0], id=visual_id),)),),
    )
    context: DesignContext = context_fixture(base)
    result: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "conflict"
    assert result.candidate is None
    assert result.diagnostics[0].code == "generated_identifier_conflict"


def test_expected_old_pins_view_and_usage_includes_unchanged_component_views() -> None:
    base: ArchitectureModel = model_fixture()
    base = replace(
        base,
        views=(
            replace(
                base.views[0],
                nodes=(
                    *base.views[0].nodes,
                    ViewNode(identifier("existing-component"), identifier("component")),
                ),
            ),
        ),
    )
    context: DesignContext = context_fixture(base)
    result: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert f"views/{identifier('view')}.json" in {item.path for item in result.expected_old}
    assert identifier("component") in result.affected_ids
    assert identifier("view") in result.affected_view_ids
