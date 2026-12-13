"""Independent accepted assignments retain their original immutable review evidence."""

from dataclasses import dataclass, replace
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select

from backend.test_helpers.applicability_http import (
    ApplicabilityHttpCase,
    accept_review,
    applicability_api_fixture,
    confirm_scope,
    prepared_proposal_fixture,
    saved_source,
    submit_and_read,
)
from backend.test_helpers.proposals import proposal_stores
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.applicability.roles import (
    responsibility_role,
)
from solution_architect_ai.application.internal.models.applicability_models import REVIEW
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.inbound.applicability_models import ApplicabilityView
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalRequirement,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    PublishDraft,
    SelectedDraftPublication,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.checks import CheckResult
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from tools.design_demo_model import fact_requirement

__all__: Final[tuple[str, ...]] = ("applicability_api_fixture", "prepared_proposal_fixture")
pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass(frozen=True)
class AcceptedPair:
    first: ProposalRecord
    second: ProposalRecord
    first_head: str


def scoped_control(context: DesignContext) -> DesignResponse:
    role: str | None = responsibility_role(context)
    component: ArchitectureObject = next(
        obj
        for obj in context.model.objects
        if obj.kind == ObjectKind.COMPONENT and Attribute("role", role or "") in obj.attributes
    )
    target: DesignAlias = next(alias for alias in context.aliases if alias.ref.id == component.id)
    selected: DesignAlias = next(
        alias for alias in context.aliases if alias.ref.id == context.requirement_ref.id
    )
    requirement: Requirement = next(
        row for row in context.model.requirements if row.id == context.requirement_ref.id
    )
    claim: DesignClaim = DesignClaim(
        statement=f"Assign the existing {role} responsibility to {component.name}.",
        evidence=(
            DesignCitation(ref=selected.alias, quote=requirement.original_text),
            DesignCitation(ref=target.alias, quote=target.pins[0].quote or ""),
            *(
                DesignCitation(
                    ref=alias.alias,
                    quote=next(
                        rule.text for rule in context.model.rules if rule.id == alias.ref.id
                    ),
                )
                for alias in context.aliases
                if alias.ref.kind == SubjectKind.RULE
            ),
        ),
    )
    return DesignResponse(
        result=DesignProposal(
            tag="propose",
            requirement_ref=selected.alias,
            choice=ReuseComponent(tag="reuse_component", existing_ref=target.alias),
            rationale=claim,
            considered_candidates=(CandidateAssessment(existing_ref=target.alias, reason=claim),),
            alternative=DesignAlternative(
                description="Another independently owned component.",
                consequences="Additional operations.",
                boundaries="No source or catalogue changes.",
                evidence=tuple(claim.evidence),
            ),
            unknown_conditions=(),
        )
    )


async def accept_requirement(api: ApplicabilityHttpCase, requirement_id: UUID) -> ProposalRecord:
    response: httpx.Response = await api.client.get(
        f"{api.root}/chats/{api.chat_id}/proposal-choices"
    )
    assert response.status_code == 200, response.text
    choices: ProposalChoices = ProposalChoices.model_validate_json(response.content)
    requirement: ProposalRequirement = next(
        row for row in choices.requirements if row.id == requirement_id
    )
    pending: ProposalView = await submit_and_read(
        api,
        f"{api.root}/chats/{api.chat_id}/proposals",
        StartProposal(
            operation_id=uuid4(),
            request_text="Assign this functional requirement within its confirmed role.",
            expected_version=choices.base_version,
            expected_digest=choices.base_digest,
            expected_base_head=choices.base_head,
            expected_observed_head=choices.observed_head,
            requirement_id=requirement.id,
            requirement_revision=requirement.revision,
            view_id=choices.views[0].id,
            confirm_evidence=True,
        ),
    )
    assert pending.status == "needs_input", pending.diagnostics
    scope: httpx.Response = await api.client.get(
        f"{api.root}/proposals/{pending.proposal_id}/applicability"
    )
    assert scope.status_code == 200, scope.text
    ready: ProposalView = await confirm_scope(
        api, pending, ApplicabilityView.model_validate_json(scope.content)
    )
    await accept_review(api, ready)
    store: SqlAlchemyProposalStore
    async with proposal_stores(api.resources.sessions).open() as store:
        return await store.get(ready.proposal_id)


async def publish_current(api: ApplicabilityHttpCase, head: str) -> httpx.Response:
    current: DraftView = await api.resources.drafts.get()
    return await api.client.post(
        f"{api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=current.version,
            expected_head=head,
            reason="Publish this separately accepted independent assignment.",
        ).model_dump(mode="json"),
    )


@pytest.fixture(name="accepted_pair")
async def accepted_pair_fixture(
    proposal_api: ApplicabilityHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> AcceptedPair:
    draft, first_command = prepared_proposal
    assert draft.model is not None
    assert draft.model.scope is not None
    second: Requirement = fact_requirement(draft.model, "CAT-QUERY")
    assert second.category == RequirementCategory.FUNCTIONAL
    assert second.id != first_command.requirement_id
    pin: SourcePin
    _, pin = await saved_source(proposal_api, "Payroll records must be retained for seven years.")
    payroll: Requirement = Requirement(
        uuid4(),
        1,
        "Payroll retention",
        RequirementCategory.CONSTRAINT,
        pin.quote or "",
        pin.quote or "",
        "needs_review",
        evidence=(pin,),
    )
    initial: ArchitectureModel = replace(
        draft.model,
        requirements=(*draft.model.requirements, payroll),
        sources=(*draft.model.sources, pin),
        scope=replace(
            draft.model.scope,
            context=(
                *draft.model.scope.context,
                Attribute(f"responsibility_role:{second.id}", "user_query_serving"),
            ),
        ),
    )
    assert not initial.relationships
    assert (await proposal_api.resources.save_model(initial, draft.version)).validation.valid

    async def generator(
        _agent: ArchitectureDesignAgent,
        context: DesignContext,
        _profile: ModelProfile,
        _budget: ExecutionBudget,
    ) -> DesignResponse:
        response: DesignResponse = scoped_control(context)
        if getattr(request, "param", False) is True and context.requirement_ref.id == second.id:
            response = with_prior_dependency(response, context, first_command.requirement_id)
        return response

    monkeypatch.setattr(ArchitectureDesignAgent, "design", generator)
    first: ProposalRecord = await accept_requirement(proposal_api, first_command.requirement_id)
    head: str = first.view.observed_head
    if getattr(request, "param", None) != "historical":
        published: httpx.Response = await publish_current(proposal_api, head)
        assert published.status_code == 200, published.text
        head = published.json()["commit_sha"]
    second_record: ProposalRecord = await accept_requirement(proposal_api, second.id)
    assert second_record.base_json == first.candidate_json
    assert second_record.view.base_version == first.view.accepted_version
    assert second_record.view.observed_head == head
    return AcceptedPair(first, second_record, head)


@pytest.mark.parametrize("accepted_pair", ["historical"], indirect=True)
@pytest.mark.parametrize("context", ["accepted", "changed"])
async def test_historical_acceptance_then_base_review_preserves_both_durable_assignment_proofs(
    proposal_api: ApplicabilityHttpCase, accepted_pair: AcceptedPair, context: str
) -> None:
    first_version: int | None = accepted_pair.first.view.accepted_version
    assert first_version is not None
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.model is not None
    assert current.model.scope is not None
    if context == "changed":
        current = await proposal_api.resources.save_model(
            replace(
                current.model,
                scope=replace(
                    current.model.scope,
                    context=(
                        *current.model.scope.context,
                        Attribute("external_context", "Changed basis"),
                    ),
                ),
            ),
            current.version,
        )
    review: DraftPublicationReview = await proposal_api.resources.service.review(
        current.task_id, first_version, accepted_pair.first_head
    )
    publication: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=first_version,
            expected_head=accepted_pair.first_head,
            reason="Publish the accepted historical assignment",
            selection=SelectedDraftPublication(
                expected_current_version=current.version,
                selected_draft_digest=review.draft_digest,
                reviewed_diff_digest=review.reviewed_diff_digest,
            ),
        ).model_dump(mode="json"),
    )
    assert publication.status_code == 200, publication.text
    h0a: str = publication.json()["commit_sha"]
    assert await proposal_api.resources.drafts.get() == current
    base_url: str = f"{proposal_api.root}/architecture-draft"
    base: httpx.Response = await proposal_api.client.get(
        f"{base_url}/base-review", params={"head": h0a}
    )
    assert base.status_code == 200, base.text
    accepted: httpx.Response = await proposal_api.client.post(
        f"{base_url}/accept-base",
        json={
            "operation_id": str(uuid4()),
            "expected_version": current.version,
            "old_base": current.base_head,
            "new_head": h0a,
            "reviewed_diff_digest": base.json()["reviewed_diff_digest"],
        },
    )
    assert accepted.status_code == 200, accepted.text
    corrected: httpx.Response = await publish_current(proposal_api, h0a)
    if context == "changed":
        assert corrected.status_code == 409, corrected.text
        assert corrected.json()["code"] == "applicability_review_stale"
        assert (await proposal_api.resources.drafts.get(current.version)) == current
        assert (
            await proposal_api.resources.repository.read_head(
                proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
            )
            == h0a
        )
        return
    assert corrected.status_code == 200, corrected.text
    result: Revision = await proposal_api.resources.repository.read_revision(
        proposal_api.resources.scope, corrected.json()["commit_sha"]
    )
    assert result.parent_shas == (h0a,)
    assert current.model is not None
    assert result.model.decisions == current.model.decisions
    assert tuple(
        check for check in result.model.checks if check.validator_id == "architect-applicability/v1"
    ) == tuple(
        check
        for check in current.model.checks
        if check.validator_id == "architect-applicability/v1"
    )


async def test_independent_accepted_addition_publishes_both_assignments_and_reviews(
    proposal_api: ApplicabilityHttpCase,
    accepted_pair: AcceptedPair,
) -> None:
    response: httpx.Response = await publish_current(proposal_api, accepted_pair.first_head)
    assert response.status_code == 200, response.text
    revision: Revision = await proposal_api.resources.repository.read_revision(
        proposal_api.resources.scope, response.json()["commit_sha"]
    )
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.model is not None
    assert revision.model.decisions == current.model.decisions
    assert (
        len(
            [
                check
                for check in revision.model.checks
                if check.validator_id == "architect-applicability/v1"
            ]
        )
        == 2
    )
    first_model: ArchitectureModel | None = proposal_api.resources.drafts.codec.decode(
        accepted_pair.first.candidate_json or ""
    ).model
    assert first_model is not None
    first_check: CheckResult = next(
        row for row in first_model.checks if row.validator_id == "architect-applicability/v1"
    )
    assert next(row for row in revision.model.checks if row.id == first_check.id) == first_check
    assert response.json()["commit_sha"] != accepted_pair.first_head


def with_prior_dependency(
    response: DesignResponse, context: DesignContext, requirement_id: UUID
) -> DesignResponse:
    assert isinstance(response.result, DesignProposal)
    prior: Decision = next(
        row
        for row in context.model.decisions
        if any(ref.id == requirement_id for ref in row.requirement_refs)
    )
    alias: DesignAlias = next(row for row in context.aliases if row.ref.id == prior.id)
    return DesignResponse.model_validate(
        response.model_dump()
        | {
            "result": response.result.model_dump()
            | {
                "rationale": response.result.rationale.model_dump()
                | {
                    "evidence": [
                        *response.result.rationale.evidence,
                        DesignCitation(ref=alias.alias, quote=prior.proposal),
                    ]
                }
            }
        }
    )


async def assert_publication_blocked(api: ApplicabilityHttpCase, pair: AcceptedPair) -> None:
    current: DraftView = await api.resources.drafts.get()
    async with api.resources.sessions() as session:
        operations: int = (
            await session.scalar(select(func.count()).select_from(ArchitectureOperationRow)) or 0
        )
    response: httpx.Response = await publish_current(api, pair.first_head)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "applicability_review_stale"
    assert (
        await api.resources.repository.read_head(
            api.resources.scope, api.resources.binding.branch_ref or ""
        )
        == pair.first_head
    )
    assert await api.resources.drafts.get() == current
    async with api.resources.sessions() as session:
        assert (
            await session.scalar(select(func.count()).select_from(ArchitectureOperationRow))
            == operations
        )


@pytest.mark.parametrize("change", ["material", "forged", "missing"])
async def test_changed_material_or_missing_or_forged_earlier_review_cannot_publish(
    proposal_api: ApplicabilityHttpCase,
    accepted_pair: AcceptedPair,
    change: str,
) -> None:
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.model is not None
    assert accepted_pair.first.applicability_json is not None
    audit_id: UUID = REVIEW.validate_json(accepted_pair.first.applicability_json).id
    changed: ArchitectureModel = current.model
    if change == "material":
        decision: Decision = next(
            row
            for row in changed.decisions
            if any(
                ref.id == accepted_pair.first.scoped_command.requirement_id
                for ref in row.requirement_refs
            )
        )
        component: UUID = next(
            ref.id for ref in decision.subject_refs if ref.kind == SubjectKind.OBJECT
        )
        changed = replace(
            changed,
            objects=tuple(
                replace(
                    row,
                    attributes=(
                        *row.attributes,
                        Attribute("responsibility", "Changed material responsibility"),
                    ),
                )
                if row.id == component
                else row
                for row in changed.objects
            ),
        )
    elif change == "forged":
        changed = replace(
            changed,
            checks=tuple(
                replace(row, details="Fabricated scope review under an existing ID")
                if row.id == audit_id
                else row
                for row in changed.checks
            ),
        )
    else:
        changed = replace(
            changed,
            checks=tuple(row for row in changed.checks if row.id != audit_id),
            decisions=tuple(
                replace(
                    row,
                    provenance=replace(
                        row.provenance,
                        subject_refs=tuple(
                            ref for ref in row.provenance.subject_refs if ref.id != audit_id
                        ),
                    ),
                )
                for row in changed.decisions
            ),
        )
    saved: DraftView = await proposal_api.resources.save_model(changed, current.version)
    assert saved.validation.valid, saved.validation.issues
    await assert_publication_blocked(proposal_api, accepted_pair)


@pytest.mark.parametrize("accepted_pair", [True], indirect=True)
async def test_explicit_dependency_does_not_qualify_as_an_independent_addition(
    proposal_api: ApplicabilityHttpCase,
    accepted_pair: AcceptedPair,
) -> None:
    assert accepted_pair.second.candidate_json is not None
    model: ArchitectureModel | None = proposal_api.resources.drafts.codec.decode(
        accepted_pair.second.candidate_json
    ).model
    assert model is not None
    assert any(
        row.provenance.decision_refs
        for row in model.decisions
        if any(
            ref.id == accepted_pair.second.scoped_command.requirement_id
            for ref in row.requirement_refs
        )
    )
    await assert_publication_blocked(proposal_api, accepted_pair)
