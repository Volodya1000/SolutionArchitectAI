"""Readiness must not manufacture support that a response omitted."""

from dataclasses import replace
from pathlib import Path
from typing import Final, Literal
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest

from backend.test_helpers.proposal_acceptance import acceptance_record
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    DesignCitation,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind
from solution_architect_ai.domain.architecture.model import Attribute
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.replay_readiness import archived_response, archived_run
from tools.design_evaluation.replay_reviews import PINS, RECORD
from tools.design_evaluation.runner import case_context

CONSTRAINT_ID: Final[UUID] = UUID("4ebf97c4-ab93-5ed9-bcfa-008e0feb2423")
RULE_ID: Final[UUID] = UUID("bfd358cb-d69e-5bb9-9fd3-2b7854f80b6d")


def with_evidence(
    response: DesignResponse,
    citations: tuple[DesignCitation, ...],
    *,
    location: Literal["rationale", "alternative", "candidate"] = "rationale",
) -> DesignResponse:
    assert isinstance(response.result, DesignProposal)
    result: DesignProposal = response.result
    if location == "rationale":
        result = result.model_copy(
            update={"rationale": result.rationale.model_copy(update={"evidence": citations})}
        )
    elif location == "alternative":
        result = result.model_copy(
            update={"alternative": result.alternative.model_copy(update={"evidence": citations})}
        )
    else:
        candidate: CandidateAssessment = result.considered_candidates[0]
        result = result.model_copy(
            update={
                "considered_candidates": (
                    candidate.model_copy(
                        update={
                            "reason": candidate.reason.model_copy(update={"evidence": citations})
                        }
                    ),
                    *result.considered_candidates[1:],
                )
            }
        )
    return response.model_copy(update={"result": result})


@pytest.fixture(name="archived_case", scope="module")
def archived_case_fixture() -> EvaluationCase:
    return load_dataset().cases[5]


@pytest.mark.parametrize("repetition", [1, 2, 3])
def test_archived_final_payload_cannot_become_an_acceptance_candidate(
    archived_case: EvaluationCase, repetition: int
) -> None:
    response: DesignResponse = archived_response(archived_run("DR-06", repetition))
    raw: str = response.model_dump_json()
    checked: DesignPreview = preview(
        case_context(archived_case), response, uuid4(), JsonArchitectureCodec()
    )
    assert checked.status == "needs_input"
    assert checked.candidate is None
    assert checked.diff == ()
    assert {issue.entity_id for issue in checked.diagnostics} == {CONSTRAINT_ID, RULE_ID}
    assert {issue.code for issue in checked.diagnostics} == {"support_applicability_unknown"}
    assert response.model_dump_json() == raw


def test_unknown_scope_is_not_resolved_by_sprinkling_complete_citations(
    archived_case: EvaluationCase,
) -> None:
    response: DesignResponse = archived_response(archived_run("DR-06", 1))
    assert isinstance(response.result, DesignProposal)
    # Even real quotes do not establish typed scope or prove the minute SLA.
    response = with_evidence(
        response,
        (
            *response.result.rationale.evidence,
            DesignCitation(ref="R1", quote=archived_case.model.requirements[0].original_text),
            DesignCitation(ref="L1", quote=archived_case.model.rules[0].text),
        ),
    )
    checked: DesignPreview = preview(
        case_context(archived_case), response, uuid4(), JsonArchitectureCodec()
    )
    assert checked.status == "needs_input"
    assert {issue.entity_id for issue in checked.diagnostics} == {CONSTRAINT_ID, RULE_ID}


@pytest.fixture(name="supported")
def supported_fixture() -> tuple[DesignContext, DesignResponse]:
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    context: DesignContext = build_context(
        base.model,
        base.pins.requirement_refs[0],
        record.command.view_id,
        record.command.request_text,
    )
    return context, DesignResponse.model_validate_json(record.response_json or "")


def test_unrelated_functional_requirement_does_not_require_a_rationale_citation(
    supported: tuple[DesignContext, DesignResponse],
) -> None:
    context, response = supported
    unrelated: Requirement = replace(
        context.model.requirements[0],
        id=UUID("ffffffff-ffff-4fff-8fff-ffffffffffff"),
        code="EXPORT",
        original_text="Export already computed reports.",
        normalized_text="Export already computed reports.",
        evidence=(),
    )
    context = build_context(
        replace(context.model, requirements=(*context.model.requirements, unrelated)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "ready"
    assert checked.candidate is not None


@pytest.mark.parametrize("quote", ["Load", "daily."])
def test_incidental_selected_requirement_quote_is_not_complete_support(
    supported: tuple[DesignContext, DesignResponse], quote: str
) -> None:
    context, response = supported
    assert isinstance(response.result, DesignProposal)
    response = with_evidence(
        response, (DesignCitation(ref="R1", quote=quote), *response.result.rationale.evidence[1:])
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "needs_input"
    assert checked.candidate is None
    assert [issue.code for issue in checked.diagnostics] == ["mandatory_support_missing"]


@pytest.mark.parametrize("status", [EvidenceStatus.UNVERIFIED, None])
def test_unverified_or_missing_source_cannot_support_a_ready_proposal(
    supported: tuple[DesignContext, DesignResponse], status: EvidenceStatus | None
) -> None:
    context, response = supported
    context = replace(
        context,
        aliases=tuple(
            replace(alias, pins=tuple(replace(pin, evidence_status=status) for pin in alias.pins))
            if status is not None and alias.ref.kind == SubjectKind.REQUIREMENT
            else replace(alias, pins=())
            if alias.ref.kind == SubjectKind.REQUIREMENT
            else alias
            for alias in context.aliases
        ),
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "needs_input"
    assert checked.candidate is None
    assert [issue.code for issue in checked.diagnostics] == ["mandatory_support_unverified"]


def role_context(context: DesignContext, *, role: str = "load") -> DesignContext:
    assert context.model.scope is not None
    text: str = "Separate loading and queries."
    original: SourcePin = context.model.requirements[0].evidence[0]
    pin: SourcePin = replace(
        original,
        id=evidence_identity(
            original.document_id,
            original.version_id,
            original.sha256,
            original.fragment_id,
            original.locator,
            text,
        ),
        quote=text,
    )
    rule: ArchitectureRule = ArchitectureRule(
        uuid4(),
        9,
        "POLICY-Z",
        text,
        "Separation",
        True,
        evidence=(pin,),
        formalization=RuleFormalization(
            expression="load|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    return build_context(
        replace(
            context.model,
            rules=(rule,),
            sources=(*context.model.sources, pin),
            scope=replace(
                context.model.scope,
                context=(Attribute(f"responsibility_role:{context.requirement_ref.id}", role),),
            ),
            objects=tuple(
                replace(item, attributes=(*item.attributes, Attribute("role", role)))
                for item in context.model.objects
            ),
        ),
        context.requirement_ref,
        context.view_id,
        context.request_text,
    )


@pytest.mark.parametrize("location", ["absent", "alternative", "candidate", "incidental"])
def test_applicable_rule_must_have_complete_support_in_the_rationale(
    supported: tuple[DesignContext, DesignResponse], location: str
) -> None:
    context, response = supported
    context = role_context(context)
    assert isinstance(response.result, DesignProposal)
    selected: DesignProposal = response.result
    citation: DesignCitation = DesignCitation(ref="L1", quote=context.model.rules[0].text)
    if location == "alternative":
        response = with_evidence(
            response, (*selected.alternative.evidence, citation), location="alternative"
        )
    elif location == "candidate":
        response = with_evidence(
            response,
            (*selected.considered_candidates[0].reason.evidence, citation),
            location="candidate",
        )
    elif location == "incidental":
        response = with_evidence(
            response,
            (*selected.rationale.evidence, DesignCitation(ref="L1", quote="loading")),
        )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "needs_input"
    assert checked.candidate is None
    assert [issue.code for issue in checked.diagnostics] == ["mandatory_support_missing"]


def test_current_fully_cited_typed_role_rule_allows_a_candidate(
    supported: tuple[DesignContext, DesignResponse],
) -> None:
    context, response = supported
    context = role_context(context)
    assert isinstance(response.result, DesignProposal)
    response = with_evidence(
        response,
        (
            *response.result.rationale.evidence,
            DesignCitation(ref="L1", quote=context.model.rules[0].text),
        ),
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "ready"
    assert checked.candidate is not None
    assert checked.candidate.decisions[0].rule_refs == (
        EntityRevision(context.model.rules[0].id, 9),
    )


def test_old_rule_revision_alias_cannot_supply_current_support(
    supported: tuple[DesignContext, DesignResponse],
) -> None:
    context, response = supported
    context = role_context(context)
    context = replace(
        context,
        aliases=tuple(
            replace(alias, ref=replace(alias.ref, revision=8)) if alias.alias == "L1" else alias
            for alias in context.aliases
        ),
    )
    assert isinstance(response.result, DesignProposal)
    response = with_evidence(
        response,
        (
            *response.result.rationale.evidence,
            DesignCitation(ref="L1", quote=context.model.rules[0].text),
        ),
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "needs_input"
    assert checked.candidate is None


def test_typed_nonapplicable_rule_is_not_implicitly_added_to_provenance(
    supported: tuple[DesignContext, DesignResponse],
) -> None:
    context, response = supported
    context = role_context(context, role="unrelated")
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "ready"
    assert checked.candidate is not None
    assert checked.candidate.decisions[0].rule_refs == ()
    assert checked.candidate.decisions[0].provenance.rule_refs == ()


@pytest.mark.parametrize("status", ["accepted", "needs_review"])
def test_constraint_scope_uncertainty_is_not_hidden_by_requirement_status(
    supported: tuple[DesignContext, DesignResponse], status: str
) -> None:
    context, response = supported
    constraint: Requirement = replace(
        context.model.requirements[0],
        id=uuid4(),
        category=RequirementCategory.CONSTRAINT,
        code="LIMIT-Z",
        status=status,
    )
    context = replace(
        context,
        model=replace(
            context.model,
            requirements=(*context.model.requirements, constraint),
        ),
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "needs_input"
    assert [issue.entity_id for issue in checked.diagnostics] == [constraint.id]
    assert [issue.code for issue in checked.diagnostics] == ["support_applicability_unknown"]


@pytest.mark.parametrize("repetition", [1, 2, 3])
def test_previously_ready_archived_review_is_rejected_at_acceptance_replay(repetition: int) -> None:
    path: Path = Path(__file__).resolve().parents[3] / (
        "docs/technical/evidence/design-readiness-2026-12-03/baseline-reviews.zip"
    )
    record: ProposalRecord
    with ZipFile(path) as archive:
        record = RECORD.validate_json(archive.read(f"DR-06-{repetition}.json"))
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    decoded: DecodedModel = codec.decode(record.base_json)
    assert decoded.model is not None
    assert decoded.validation.valid
    assert record.view.status == "ready"
    base: VerifiedProposalBase = VerifiedProposalBase(
        decoded.model, PINS.validate_json(record.pins_json)
    )
    with pytest.raises(ArchitectureFailure) as stopped:
        validated_candidate(record, base, codec)
    assert stopped.value.code == "proposal_review_conflict"


@pytest.mark.parametrize("order", ["complete", "reversed", "truncated"])
def test_long_fact_requires_complete_ordered_quotes_from_the_current_record(
    supported: tuple[DesignContext, DesignResponse], order: str
) -> None:
    context, response = supported
    assert isinstance(response.result, DesignProposal)
    text: str = "A" * 1300 + "B" * 1302
    original: SourcePin = context.model.requirements[0].evidence[0]
    pin: SourcePin = replace(
        original,
        id=evidence_identity(
            original.document_id,
            original.version_id,
            original.sha256,
            original.fragment_id,
            original.locator,
            text,
        ),
        quote=text,
    )
    requirement: Requirement = replace(
        context.model.requirements[0],
        original_text=text,
        normalized_text=text,
        evidence=(pin,),
    )
    context = build_context(
        replace(context.model, requirements=(requirement,), sources=(*context.model.sources, pin)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
    )
    chunks: list[str] = [text[:1300], text[1300:]]
    if order == "reversed":
        chunks.reverse()
    elif order == "truncated":
        chunks[-1] = chunks[-1][:-1]
    target: DesignCitation = response.result.rationale.evidence[1]
    response = with_evidence(
        response, (*(DesignCitation(ref="R1", quote=chunk) for chunk in chunks), target)
    )
    response = with_evidence(response, (target,), location="alternative")
    response = with_evidence(response, (target,), location="candidate")
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == ("ready" if order == "complete" else "needs_input")
    assert (checked.candidate is not None) == (order == "complete")


def test_verified_pin_from_another_catalogue_cannot_verify_current_support(
    supported: tuple[DesignContext, DesignResponse],
) -> None:
    context, response = supported
    context = replace(
        context,
        aliases=tuple(
            replace(alias, pins=tuple(replace(pin, version_id=uuid4()) for pin in alias.pins))
            if alias.ref.kind == SubjectKind.REQUIREMENT
            else alias
            for alias in context.aliases
        ),
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "needs_input"
    assert [issue.code for issue in checked.diagnostics] == ["mandatory_support_unverified"]


def test_an_additional_original_quote_does_not_hide_verified_normalized_support(
    supported: tuple[DesignContext, DesignResponse],
) -> None:
    context, response = supported
    requirement: Requirement = replace(
        context.model.requirements[0],
        original_text="Load data once per day.",
    )
    context = build_context(
        replace(context.model, requirements=(requirement,)),
        context.requirement_ref,
        context.view_id,
        context.request_text,
    )
    assert isinstance(response.result, DesignProposal)
    response = with_evidence(
        response,
        (
            *response.result.rationale.evidence,
            DesignCitation(ref="R1", quote=requirement.original_text),
        ),
    )
    checked: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert checked.status == "ready"
    assert checked.candidate is not None
