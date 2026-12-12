from dataclasses import replace
from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.proposal_acceptance import acceptance_record, acceptance_response
from solution_architect_ai.application.internal.architecture.design.component_candidate import (
    chosen_component,
)
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.design.preview_validation import (
    checked_proposal,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.publication.applicability_review import (
    ambiguous_obligations,
    applicability_snapshot,
    checked_review,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityAudit,
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignClaim,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.replay_readiness import archived_response, archived_run
from tools.design_evaluation.runner import case_context

PAYROLL: Final[UUID] = UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")


@pytest.fixture(name="mixed")
def mixed_fixture() -> tuple[DesignContext, DesignResponse]:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    original: Requirement = base.model.requirements[0]
    old: SourcePin = original.evidence[0]
    text: str = "Payroll records last seven years."
    pin: SourcePin = replace(
        old,
        id=evidence_identity(
            old.document_id, old.version_id, old.sha256, old.fragment_id, old.locator, text
        ),
        quote=text,
    )
    unrelated: Requirement = replace(
        original,
        id=PAYROLL,
        code="Payroll retention",
        category=RequirementCategory.CONSTRAINT,
        original_text="Payroll records last seven years.",
        normalized_text="Payroll records last seven years.",
        evidence=(pin,),
    )
    context: DesignContext = build_context(
        replace(base.model, requirements=(original, unrelated), sources=(*base.model.sources, pin)),
        base.pins.requirement_refs[0],
        record.command.view_id,
        record.command.request_text,
    )
    return context, DesignResponse.model_validate_json(record.response_json or "")


def confirmation(
    context: DesignContext,
    response: DesignResponse,
    proposal_id: UUID,
    choices: tuple[ApplicabilityChoice, ...],
) -> ApplicabilityReview:
    return checked_review(
        context,
        response,
        proposal_id,
        choices,
        audit=ApplicabilityAudit(uuid4(), "Architect", datetime.now(UTC), uuid4()),
        expected_snapshot=applicability_snapshot(context, response, proposal_id),
    )


def excluded() -> ApplicabilityChoice:
    return ApplicabilityChoice(
        kind=SubjectKind.REQUIREMENT,
        id=PAYROLL,
        revision=1,
        applicability=Applicability.NOT_APPLICABLE,
        reason="This assignment does not change payroll.",
        semantic_reviewed=False,
    )


def test_explicit_scoped_exclusion_allows_the_existing_supported_candidate(
    mixed: tuple[DesignContext, DesignResponse],
) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    identifier: UUID = uuid4()
    assert preview(context, response, identifier, JsonArchitectureCodec()).status == "needs_input"
    review: ApplicabilityReview = confirmation(context, response, identifier, (excluded(),))
    result: DesignPreview = preview(
        context, response, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert result.status == "ready"
    assert result.candidate is not None
    assert result.candidate.checks[-1].id == review.id
    assert result.candidate.checks[-1].validator_id == "architect-applicability/v1"


@pytest.mark.parametrize("change", ["roles", "provenance", "catalogue", "revision", "scope"])
def test_review_does_not_survive_changed_trusted_context(
    mixed: tuple[DesignContext, DesignResponse],
    change: str,
) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    identifier: UUID = uuid4()
    review: ApplicabilityReview = confirmation(context, response, identifier, (excluded(),))
    model: ArchitectureModel = context.model
    if change == "roles":
        model = replace(
            model,
            objects=tuple(
                replace(o, attributes=(*o.attributes, Attribute("role", "changed")))
                for o in model.objects
            ),
        )
    elif change == "provenance":
        model = replace(
            model,
            objects=tuple(
                replace(o, provenance=replace(o.provenance, author="Other author"))
                for o in model.objects
            ),
        )
    elif change == "catalogue":
        model = replace(
            model, requirements=(*model.requirements, replace(model.requirements[1], id=uuid4()))
        )
    elif change == "revision":
        model = replace(
            model, requirements=(model.requirements[0], replace(model.requirements[1], revision=2))
        )
    else:
        assert model.scope is not None
        model = replace(model, scope=replace(model.scope, task_id=uuid4()))
    changed: DesignContext = replace(context, model=model)
    result: DesignPreview = preview(
        changed, response, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert result.status == "needs_input"
    assert result.candidate is None


def test_incomplete_and_duplicate_catalogue_answers_are_rejected(
    mixed: tuple[DesignContext, DesignResponse],
) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    with pytest.raises(ValueError, match="catalogue"):
        confirmation(context, response, uuid4(), ())
    with pytest.raises(ValueError, match="catalogue"):
        confirmation(context, response, uuid4(), (excluded(), excluded()))


@pytest.mark.parametrize("repetition", [1, 2, 3])
def test_archived_dr06_remains_unsupported_after_applicable_scope_confirmation(
    repetition: int,
) -> None:
    context: DesignContext = case_context(load_dataset().cases[5])
    response: DesignResponse = archived_response(archived_run("DR-06", repetition))
    identifier: UUID = uuid4()
    choices: tuple[ApplicabilityChoice, ...] = tuple(
        ApplicabilityChoice(
            kind=kind,
            id=record.id,
            revision=record.revision,
            applicability=Applicability.APPLICABLE,
            reason="The architect confirms this scope.",
            semantic_reviewed=True,
        )
        for kind, record in ambiguous_obligations(context)
    )
    review: ApplicabilityReview = confirmation(context, response, identifier, choices)
    result: DesignPreview = preview(
        context, response, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert result.status == "needs_input"
    assert result.candidate is None
    assert {issue.code for issue in result.diagnostics} == {"mandatory_support_missing"}


def test_unresolved_does_not_mean_excluded(mixed: tuple[DesignContext, DesignResponse]) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    identifier: UUID = uuid4()
    choice: ApplicabilityChoice = ApplicabilityChoice(
        kind=SubjectKind.REQUIREMENT,
        id=PAYROLL,
        revision=1,
        applicability=Applicability.UNRESOLVED,
        reason="",
        semantic_reviewed=False,
    )
    review: ApplicabilityReview = confirmation(context, response, identifier, (choice,))
    result: DesignPreview = preview(
        context, response, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert result.status == "needs_input"
    assert result.candidate is None


@pytest.mark.parametrize("semantic_reviewed", [False, True])
def test_applicable_condition_requires_verified_linkage_and_separate_human_judgment(
    mixed: tuple[DesignContext, DesignResponse],
    semantic_reviewed: bool,
) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    assert isinstance(response.result, DesignProposal)
    alias: str = next(
        item.alias
        for item in context.aliases
        if item.ref == SubjectRef(SubjectKind.REQUIREMENT, PAYROLL, 1)
    )
    result: DesignProposal = response.result
    supported: DesignResponse = DesignResponse.model_validate(
        response.model_dump()
        | {
            "result": result.model_dump()
            | {
                "rationale": DesignClaim(
                    statement=result.rationale.statement,
                    evidence=(
                        *result.rationale.evidence,
                        DesignCitation(
                            ref=alias, quote=context.model.requirements[1].original_text
                        ),
                    ),
                ).model_dump()
            }
        }
    )
    identifier: UUID = uuid4()
    choice: ApplicabilityChoice = ApplicabilityChoice(
        kind=SubjectKind.REQUIREMENT,
        id=PAYROLL,
        revision=1,
        applicability=Applicability.APPLICABLE,
        reason="This synthetic assignment includes the retention responsibility.",
        semantic_reviewed=semantic_reviewed,
    )
    review: ApplicabilityReview = confirmation(context, supported, identifier, (choice,))
    candidate: DesignPreview = preview(
        context, supported, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert candidate.status == ("ready" if semantic_reviewed else "needs_input")
    if not semantic_reviewed:
        assert {issue.code for issue in candidate.diagnostics} == {
            "support_semantic_review_required"
        }


def test_excluding_an_unverified_row_does_not_clear_it(
    mixed: tuple[DesignContext, DesignResponse],
) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    unverified: SourcePin = replace(
        context.model.requirements[1].evidence[0], evidence_status=EvidenceStatus.UNVERIFIED
    )
    model: ArchitectureModel = replace(
        context.model,
        sources=(*context.model.sources[:-1], unverified),
        requirements=(
            context.model.requirements[0],
            replace(context.model.requirements[1], evidence=(unverified,)),
        ),
    )
    context = build_context(model, context.requirement_ref, context.view_id, context.request_text)
    identifier: UUID = uuid4()
    review: ApplicabilityReview = confirmation(context, response, identifier, (excluded(),))
    candidate: DesignPreview = preview(
        context, response, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert candidate.status == "needs_input"
    assert {issue.code for issue in candidate.diagnostics} == {"mandatory_support_unverified"}


@pytest.mark.parametrize("change", ["proposal", "target", "request", "selected-requirement"])
def test_confirmation_is_bound_to_the_reviewed_assignment(
    mixed: tuple[DesignContext, DesignResponse],
    change: str,
) -> None:
    context: DesignContext
    response: DesignResponse
    context, response = mixed
    identifier: UUID = uuid4()
    other_id: UUID = uuid4()
    if change == "target":
        assert isinstance(response.result, DesignProposal)
        target: ArchitectureObject = chosen_component(context, response.result, identifier)
        context = build_context(
            replace(
                context.model,
                objects=(
                    *context.model.objects,
                    replace(target, id=other_id, name="Another supported loader"),
                ),
            ),
            context.requirement_ref,
            context.view_id,
            context.request_text,
        )
        response = acceptance_response(context, target.id)
    review: ApplicabilityReview = confirmation(context, response, identifier, (excluded(),))
    changed: DesignResponse = response
    if change == "proposal":
        identifier = uuid4()
    elif change == "target":
        changed = acceptance_response(context, other_id)
        assert isinstance(checked_proposal(context, changed), DesignProposal)
    elif change == "request":
        context = replace(context, request_text="Changed assignment scope")
    else:
        context = replace(context, requirement_ref=EntityRevision(PAYROLL, 1))
    candidate: DesignPreview = preview(
        context, changed, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert candidate.status != "ready"
    assert candidate.candidate is None


@pytest.mark.parametrize("case_index", [0, 3])
def test_archived_dr01_and_dr04_still_need_missing_support_after_explicit_scope_review(
    case_index: int,
) -> None:
    case: EvaluationCase = load_dataset().cases[case_index]
    context: DesignContext = case_context(case)
    response: DesignResponse = archived_response(archived_run(case.case_id, 1))
    identifier: UUID = uuid4()
    review: ApplicabilityReview = confirmation(
        context,
        response,
        identifier,
        tuple(
            ApplicabilityChoice(
                kind=kind,
                id=item.id,
                revision=item.revision,
                applicability=Applicability.APPLICABLE,
                reason="Explicitly applicable in this archived fixture",
                semantic_reviewed=True,
            )
            for kind, item in ambiguous_obligations(context)
        ),
    )
    candidate: DesignPreview = preview(
        context, response, identifier, JsonArchitectureCodec(), applicability=review
    )
    assert candidate.status == "needs_input"
    assert any(
        issue.code == "mandatory_support_missing"
        and issue.entity_id
        == next(item.id for item in context.model.requirements if item.code == "R-06")
        for issue in candidate.diagnostics
    )
