from dataclasses import replace
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Final
from uuid import UUID, uuid5

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.design.design_rules import (
    preflight_question,
)
from solution_architect_ai.application.internal.architecture.design.design_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    CreateInternalComponent,
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
    AnalysisSourceVersion,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    Provenance,
    TaskArchitectureScope,
    View,
    ViewFolder,
    ViewNode,
)
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    insert_decision,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

NAMESPACE: Final[UUID] = UUID("3558519b-3116-4586-ad62-8532b62df208")


def identifier(name: str) -> UUID:
    return uuid5(NAMESPACE, name)


def model_fixture() -> ArchitectureModel:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    pin: SourcePin = SourcePin(
        id=evidence_identity(
            identifier("doc"),
            identifier("version"),
            "a" * 64,
            identifier("fragment"),
            locator,
            "Load sales daily.",
        ),
        document_id=identifier("doc"),
        version_id=identifier("version"),
        sha256="a" * 64,
        fragment_id=identifier("fragment"),
        locator=locator,
        quote="Load sales daily.",
        parser_version="test-1",
        parse_digest="b" * 64,
        evidence_status=EvidenceStatus.VERIFIED,
    )
    requirement: Requirement = Requirement(
        identifier("req"),
        3,
        "R-X",
        RequirementCategory.FUNCTIONAL,
        "Load sales daily.",
        "Load sales daily.",
        "needs_review",
        evidence=(pin,),
    )
    owner: ArchitectureObject = ArchitectureObject(
        identifier("owner"), "Reporting", ObjectKind.SYSTEM, Provenance("manual", "architect")
    )
    component: ArchitectureObject = ArchitectureObject(
        identifier("component"),
        "Neutral A",
        ObjectKind.COMPONENT,
        Provenance("manual", "architect", source_ids=(pin.id,), basis=("Scheduled ingestion",)),
        attributes=(Attribute("responsibility", "Load sales daily."),),
        owner_id=owner.id,
    )
    other: ArchitectureObject = ArchitectureObject(
        identifier("other"),
        "Neutral B",
        ObjectKind.COMPONENT,
        Provenance("manual", "architect"),
        owner_id=owner.id,
        attributes=(Attribute("role", "user_query_serving"),),
    )
    folder: ViewFolder = ViewFolder(identifier("folder"), "Logical")
    view: View = View(
        identifier("view"),
        "Daily reporting",
        folder.id,
        "logical",
        nodes=(ViewNode(identifier("manual-node"), other.id, 67, 89, "Manual label"),),
    )
    return ArchitectureModel(
        identifier("workspace"),
        "Synthetic reporting",
        objects=(owner, component, other),
        sources=(pin,),
        requirements=(requirement,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
        scope=TaskArchitectureScope(identifier("task"), "Task"),
    )


def context_fixture(model: ArchitectureModel | None = None) -> DesignContext:
    return build_context(
        model or model_fixture(),
        EntityRevision(identifier("req"), 3),
        identifier("view"),
        "Assign daily sales ingestion.",
    )


def alias_for(context: DesignContext, kind: SubjectKind, name: str) -> str:
    return next(
        item.alias
        for item in context.aliases
        if item.ref.kind == kind and item.ref.id == identifier(name)
    )


def response_fixture(context: DesignContext) -> DesignResponse:
    selected: str = alias_for(context, SubjectKind.REQUIREMENT, "req")
    component: str = alias_for(context, SubjectKind.OBJECT, "component")
    claim: DesignClaim = DesignClaim(
        statement="Existing component has the documented responsibility.",
        evidence=(
            DesignCitation(ref=selected, quote="Load sales daily."),
            DesignCitation(ref=component, quote="Load sales daily."),
        ),
    )
    return DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=selected,
            choice=ReuseComponent(tag="reuse_component", existing_ref=component),
            rationale=claim,
            considered_candidates=(CandidateAssessment(existing_ref=component, reason=claim),),
            alternative=DesignAlternative(
                description="Create a separately operated internal loader.",
                consequences="Adds an independently deployed component and maintenance cost.",
                boundaries="No external systems or interfaces are added.",
                evidence=tuple(claim.evidence),
            ),
            unknown_conditions=(),
        )
    )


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


def test_context_is_reproducible_contains_exact_pins_and_full_frozen_catalogue() -> None:
    base: ArchitectureModel = model_fixture()
    context: DesignContext = context_fixture(base)
    reordered: DesignContext = context_fixture(replace(base, objects=tuple(reversed(base.objects))))
    assert context.input_digest == reordered.input_digest
    assert context.input_digest == sha256(context.manifest_json.encode()).hexdigest()
    assert "Manual label" in context.manifest_json
    assert "Load sales daily." in context.manifest_json
    selected: str = alias_for(context, SubjectKind.REQUIREMENT, "req")
    binding: DesignAlias = next(item for item in context.aliases if item.alias == selected)
    assert binding.ref == SubjectRef(SubjectKind.REQUIREMENT, identifier("req"), 3)
    assert binding.pins == base.requirements[0].evidence
    assert context_fixture(replace(base, name="Another model")).input_digest != context.input_digest


@pytest.mark.parametrize("field", ["commands", "shell", "extra"])
def test_schema_forbids_unbounded_operations_and_unknown_fields(field: str) -> None:
    response: DesignResponse = response_fixture(context_fixture())
    payload: dict[str, object] = response.model_dump()
    result: object = payload["result"]
    assert isinstance(result, dict)
    result[field] = "arbitrary operation"
    with pytest.raises(ValidationError, match="extra_forbidden"):
        DesignResponse.model_validate(payload)


def test_schema_rejects_blank_text_and_unknown_discriminators() -> None:
    with pytest.raises(ValidationError):
        DesignNeedsInput(
            tag="needs_input",
            question="  ",
            gap="missing responsibility",
            dependent_decision="Choose component",
            available_evidence=(),
        )
    with pytest.raises(ValidationError, match="union_tag_invalid"):
        DesignResponse.model_validate({"result": {"tag": "execute"}})


def test_citations_preserve_exact_source_whitespace_and_reject_blank_quotes() -> None:
    citation: DesignCitation = DesignCitation(ref="R1", quote="  source text\n")
    assert citation.quote == "  source text\n"
    with pytest.raises(ValidationError):
        DesignCitation(ref="R1", quote="  ")


def test_component_name_is_not_a_documented_responsibility() -> None:
    base: ArchitectureModel = model_fixture()
    base = replace(
        base,
        objects=tuple(
            replace(
                item,
                name="Load sales daily.",
                attributes=(),
                provenance=Provenance("manual", "architect"),
            )
            if item.id == identifier("component")
            else item
            for item in base.objects
        ),
    )
    context: DesignContext = context_fixture(base)
    with pytest.raises(EvidenceValidationFailure, match="responsibility"):
        validate_design(response_fixture(context), context)


def test_reuse_must_cite_the_selected_components_explicit_responsibility_fact() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = response_fixture(context)
    assert isinstance(response.result, DesignProposal)
    requirement_only: DesignClaim = DesignClaim(
        statement="Assignment is suitable.",
        evidence=(
            DesignCitation(
                ref=alias_for(context, SubjectKind.REQUIREMENT, "req"), quote="Load sales daily."
            ),
        ),
    )
    response = response.model_copy(
        update={
            "result": response.result.model_copy(
                update={
                    "rationale": requirement_only,
                    "considered_candidates": [
                        CandidateAssessment(
                            existing_ref=alias_for(context, SubjectKind.OBJECT, "component"),
                            reason=requirement_only,
                        )
                    ],
                }
            )
        }
    )
    with pytest.raises(EvidenceValidationFailure, match="responsibility"):
        validate_design(response, context)


def test_claim_quotes_cannot_be_borrowed_from_a_different_alias() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = response_fixture(context)
    assert isinstance(response.result, DesignProposal)
    wrong: DesignCitation = DesignCitation(
        ref=alias_for(context, SubjectKind.OBJECT, "other"), quote="Load sales daily."
    )
    response = response.model_copy(
        update={
            "result": response.result.model_copy(
                update={
                    "rationale": DesignClaim(statement="Incorrect attribution", evidence=(wrong,))
                }
            )
        }
    )
    with pytest.raises(EvidenceValidationFailure, match="quote"):
        validate_design(response, context)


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


def test_create_with_data_owner_returns_domain_diagnostic_without_modifying_base() -> None:
    base: ArchitectureModel = model_fixture()
    data: ArchitectureObject = ArchitectureObject(
        identifier("data"), "Sales data", ObjectKind.DATA, Provenance("manual", "architect")
    )
    base = replace(base, objects=(base.objects[0], base.objects[2], data))
    context: DesignContext = context_fixture(base)
    claim: DesignClaim = DesignClaim(
        statement="A new internal loader is needed.",
        evidence=(
            DesignCitation(
                ref=alias_for(context, SubjectKind.REQUIREMENT, "req"), quote="Load sales daily."
            ),
        ),
    )
    response: DesignResponse = DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=alias_for(context, SubjectKind.REQUIREMENT, "req"),
            choice=CreateInternalComponent(
                tag="create_internal_component",
                local_key="daily-loader",
                name="Internal loader",
                owner_ref=alias_for(context, SubjectKind.OBJECT, "data"),
                responsibility="Load sales daily.",
                necessity="No documented loader exists.",
            ),
            rationale=claim,
            considered_candidates=(
                CandidateAssessment(
                    existing_ref=alias_for(context, SubjectKind.OBJECT, "other"), reason=claim
                ),
            ),
            alternative=DesignAlternative(
                description="Assign manual ingestion.",
                consequences="Requires daily operator work.",
                boundaries="No new component.",
                evidence=tuple(claim.evidence),
            ),
            unknown_conditions=(),
        )
    )
    result: DesignPreview = preview(
        context, response, identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "invalid"
    assert any(
        item.field == "result.choice.owner_ref"
        and "actual=object.data expected=object.system" in item.message
        for item in result.diagnostics
    )
    assert not base.decisions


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


def test_bound_role_rule_rejects_renamed_query_component_and_preserves_rule_revision() -> None:
    base: ArchitectureModel = model_fixture()
    assert base.scope is not None
    rule: ArchitectureRule = ArchitectureRule(
        identifier("separation-rule"),
        4,
        "ANY-CODE",
        "Separate ingestion from serving user queries.",
        "Separate the two responsibilities.",
        True,
        evidence=base.requirements[0].evidence,
        formalization=RuleFormalization(
            status="confirmed",
            expression="sales_ingestion|user_query_serving",
            validator_id="component-responsibility-separation/v1",
        ),
    )
    base = replace(
        base,
        rules=(rule,),
        scope=replace(
            base.scope,
            context=(Attribute(f"responsibility_role:{identifier('req')}", "sales_ingestion"),),
        ),
        objects=tuple(
            replace(
                item,
                name="Completely renamed",
                attributes=(*item.attributes, Attribute("role", "user_query_serving")),
            )
            if item.id == identifier("component")
            else item
            for item in base.objects
        ),
    )
    context: DesignContext = context_fixture(base)
    result: DesignPreview = preview(
        context, response_fixture(context), identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "invalid"
    assert any(
        item.code == "mandatory_role_conflict"
        and item.entity_id == rule.id
        and item.field == "choice.existing_ref"
        for item in result.diagnostics
    )


def test_unknown_role_under_bound_rule_requires_input_before_generation() -> None:
    base: ArchitectureModel = model_fixture()
    rule: ArchitectureRule = ArchitectureRule(
        identifier("rule"),
        1,
        None,
        "Separate roles.",
        "Separate roles.",
        True,
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    context: DesignContext = context_fixture(replace(base, rules=(rule,)))
    result: DesignResponse | None = preflight_question(context)
    assert result is not None
    assert isinstance(result.result, DesignNeedsInput)
    assert "роль" in result.result.question


@pytest.mark.parametrize("prefix", ["", " \n\t" * 1000])
def test_long_rule_preflight_cites_bounded_exact_nonblank_text(prefix: str) -> None:
    base: ArchitectureModel = model_fixture()
    text: str = prefix + "Separate responsibility roles. " * 150
    rule: ArchitectureRule = ArchitectureRule(
        identifier("long-rule"),
        1,
        None,
        text,
        "Separate roles.",
        True,
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    context: DesignContext = context_fixture(replace(base, rules=(rule,)))
    assert validate_model(context.model).valid
    response: DesignResponse | None = preflight_question(context)
    assert response is not None
    assert isinstance(response.result, DesignNeedsInput)
    citation: DesignCitation = response.result.available_evidence[0]
    assert citation.quote == text.lstrip()[:2000]
    assert len(citation.quote) == 2000
    assert citation.quote.strip()
    validate_design(response, context)


def test_whitespace_only_rule_preflight_has_no_fabricated_citation() -> None:
    base: ArchitectureModel = model_fixture()
    rule: ArchitectureRule = ArchitectureRule(
        identifier("blank-rule"),
        1,
        None,
        " \n\t" * 1000,
        "",
        True,
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    context: DesignContext = context_fixture(replace(base, rules=(rule,)))
    assert validate_model(context.model).valid
    response: DesignResponse | None = preflight_question(context)
    assert response is not None
    assert isinstance(response.result, DesignNeedsInput)
    assert not response.result.available_evidence


def test_create_cannot_duplicate_an_explicit_existing_responsibility() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = response_fixture(context)
    assert isinstance(response.result, DesignProposal)
    response = response.model_copy(
        update={
            "result": response.result.model_copy(
                update={
                    "choice": CreateInternalComponent(
                        tag="create_internal_component",
                        local_key="new-loader",
                        name="New loader",
                        owner_ref=alias_for(context, SubjectKind.OBJECT, "owner"),
                        responsibility="Load sales daily.",
                        necessity="Another loader is wanted.",
                    )
                }
            )
        }
    )
    result: DesignPreview = preview(
        context, response, identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "invalid"
    assert result.diagnostics[0].message == "documented_responsibility_already_exists"


def test_create_allocates_stable_ids_and_preserves_existing_records() -> None:
    base: ArchitectureModel = model_fixture()
    original_pin: SourcePin = next(item for item in base.sources if isinstance(item, SourcePin))
    rule_pin: SourcePin = replace(
        original_pin,
        id=evidence_identity(
            original_pin.document_id,
            original_pin.version_id,
            original_pin.sha256,
            original_pin.fragment_id,
            original_pin.locator,
            "Separate roles.",
        ),
        quote="Separate roles.",
    )
    base = replace(
        base, objects=tuple(item for item in base.objects if item.id != identifier("component"))
    )
    assert base.scope is not None
    base = replace(
        base,
        sources=(*base.sources, rule_pin),
        rules=(
            ArchitectureRule(
                identifier("separation"),
                1,
                None,
                "Separate roles.",
                "Separate roles.",
                True,
                evidence=(rule_pin,),
                formalization=RuleFormalization(
                    expression="ingestion|user_query_serving",
                    validator_id="component-responsibility-separation/v1",
                ),
            ),
        ),
        scope=replace(
            base.scope,
            context=(Attribute(f"responsibility_role:{identifier('req')}", "ingestion"),),
        ),
    )
    context: DesignContext = context_fixture(base)
    selected: str = alias_for(context, SubjectKind.REQUIREMENT, "req")
    claim: DesignClaim = DesignClaim(
        statement="No documented ingestion component exists.",
        evidence=(
            DesignCitation(ref=selected, quote="Load sales daily."),
            DesignCitation(
                ref=alias_for(context, SubjectKind.RULE, "separation"), quote="Separate roles."
            ),
        ),
    )
    response: DesignResponse = DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=selected,
            choice=CreateInternalComponent(
                tag="create_internal_component",
                local_key="daily-loader",
                name="Daily loader",
                responsibility="Load sales daily.",
                necessity="A dedicated internal responsibility is missing.",
                owner_ref=alias_for(context, SubjectKind.OBJECT, "owner"),
            ),
            rationale=claim,
            considered_candidates=(),
            alternative=DesignAlternative(
                description="Manual ingestion",
                consequences="Daily operator effort.",
                boundaries="No new component.",
                evidence=tuple(claim.evidence),
            ),
            unknown_conditions=(),
        )
    )
    result: DesignPreview = preview(
        context, response, identifier("proposal"), JsonArchitectureCodec()
    )
    assert result.status == "ready"
    assert result.candidate is not None
    assert result.candidate.objects[:-1] == base.objects
    created: ArchitectureObject = result.candidate.objects[-1]
    assert created.id == uuid5(identifier("proposal"), "component/v1/daily-loader")
    assert created.kind == ObjectKind.COMPONENT
    assert created.owner_id == identifier("owner")
    assert created.provenance.kind == "ai"
    assert created.provenance.source_ids == tuple(sorted((original_pin.id, rule_pin.id), key=str))
    assert result.bindings[0].id == created.id
    assert validate_model(result.candidate).valid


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


def test_analysis_aliases_preserve_exact_question_revision_author_time_and_risk_binding() -> None:
    base: ArchitectureModel = model_fixture()
    requirement_ref: EntityRevision = EntityRevision(identifier("req"), 3)
    question: AnalysisQuestion = AnalysisQuestion(
        identifier("question"),
        "responsibility",
        2,
        "Who owns daily loading?",
        "No operator was specified.",
        "Select the responsible component.",
        False,
        (identifier("req"),),
        (),
        status="answered",
    )
    answer: AnalysisAnswer = AnalysisAnswer(
        identifier("answer-operation"),
        identifier("run"),
        question.id,
        2,
        identifier("answer-decision"),
        "fact",
        "The ingestion team owns loading.",
        "Documented operator responsibility.",
        identifier("author"),
        "Architect",
        datetime(2026, 12, 1, tzinfo=UTC),
        (identifier("req"),),
        source_versions=(AnalysisSourceVersion(identifier("version"), "a" * 64),),
        resolution="accepted",
    )
    risk: AnalysisRisk = AnalysisRisk(
        identifier("risk"),
        answer.decision_id,
        "Operator availability",
        "Document a backup operator.",
    )
    analysis: AnalysisSnapshot = AnalysisSnapshot(
        identifier("run"),
        2,
        5,
        "c" * 64,
        (requirement_ref,),
        questions=(question,),
        answers=(answer,),
        risks=(risk,),
    )
    context: DesignContext = context_fixture(replace(base, analysis=analysis))
    question_alias: DesignAlias = next(
        item for item in context.aliases if item.alias.startswith("Q")
    )
    answer_alias: DesignAlias = next(item for item in context.aliases if item.alias.startswith("A"))
    risk_alias: DesignAlias = next(item for item in context.aliases if item.alias.startswith("K"))
    assert question_alias.analysis_ref is not None
    assert question_alias.analysis_ref.id == question.id
    assert question_alias.analysis_ref.revision == 2
    assert answer_alias.analysis_ref is not None
    assert answer_alias.analysis_ref.question_id == question.id
    assert answer_alias.analysis_ref.question_revision == 2
    assert answer_alias.analysis_ref.decision_id == answer.decision_id
    assert answer_alias.pins == base.requirements[0].evidence
    assert "Architect" in answer_alias.text
    assert "2026-12-01T00:00:00+00:00" in answer_alias.text
    assert "resolution: accepted" in answer_alias.text
    assert risk_alias.analysis_ref is not None
    assert risk_alias.analysis_ref.decision_id == answer.decision_id
    assert "Operator availability" in risk_alias.text
