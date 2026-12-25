from dataclasses import replace
from uuid import uuid5

from backend.test_helpers.design_catalogue import (
    alias_for,
    context_fixture,
    identifier,
    model_fixture,
    response_fixture,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    CreateInternalComponent,
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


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
