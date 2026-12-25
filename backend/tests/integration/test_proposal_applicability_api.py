import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from hashlib import sha256
from typing import Final
from uuid import UUID, uuid4, uuid5

import httpx
import pytest
from pydantic import JsonValue
from sqlalchemy import update
from sqlalchemy.exc import DBAPIError

from backend.test_helpers.applicability_http import (
    ApplicabilityHttpCase,
    accept_review,
    applicability_api_fixture,
    confirm_scope,
    exclude_payroll,
    mixed_proposal_fixture,
    prepared_proposal_fixture,
    saved_source,
    submit_and_read,
)
from backend.test_helpers.proposals import proposal_stores
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.applicability_models import REVIEW
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignClaim,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.publication_models import PublishDraft
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.di.providers.architecture import TaskContextResolver
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
)
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow, ProposalRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

# Explicit fixture exports let pytest discover the shared preparation without test-module imports.
__all__: Final[tuple[str, ...]] = (
    "applicability_api_fixture",
    "mixed_proposal_fixture",
    "prepared_proposal_fixture",
)

type ResolveTask = Callable[
    [TaskContextResolver, UUID, TaskAccess], Awaitable[ArchitectureTaskContext]
]

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_explicit_scope_confirmation_accepts_once_and_publishes_separately(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
) -> None:
    pending, review, _ = mixed_proposal
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        original: ProposalRecord = await store.get(pending.proposal_id)
    ready: ProposalView = await confirm_scope(proposal_api, pending, review)
    accepted: ProposalView = await accept_review(proposal_api, ready)
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(pending.proposal_id)
    assert saved.response_json == original.response_json
    assert saved.base_json == original.base_json
    assert saved.applicability_json is not None
    assert accepted.accepted_digest == ready.candidate_digest
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.canonical_json == saved.candidate_json
    before: str = await proposal_api.resources.repository.read_head(
        proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
    )
    assert before == pending.observed_head
    publication: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=current.version,
            expected_head=before,
            reason="Publish the separately accepted architect scope review.",
        ).model_dump(mode="json"),
    )
    assert publication.status_code == 200, publication.text
    published: Revision = await proposal_api.resources.repository.read_revision(
        proposal_api.resources.scope, publication.json()["commit_sha"]
    )
    assert current.model is not None
    assert published.model.decisions == current.model.decisions
    assert any(
        check.validator_id == "architect-applicability/v1" for check in published.model.checks
    )


@pytest.mark.parametrize(
    "failure", ["snapshot", "coverage", "duplicate", "revision", "formal-rule", "unresolved"]
)
async def test_scope_confirmation_cannot_silently_clear_unreviewed_material(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    failure: str,
) -> None:
    pending, review, _ = mixed_proposal
    command: ConfirmApplicability = exclude_payroll(review)
    choice: ApplicabilityChoice = command.choices[0]
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.model is not None
    formal_rule: ArchitectureRule = current.model.rules[0]
    mutations: dict[str, dict[str, object]] = {
        "snapshot": {"snapshot_digest": "0" * 64},
        "coverage": {"choices": ()},
        "duplicate": {"choices": (choice, choice)},
        "revision": {
            "choices": (ApplicabilityChoice.model_validate(choice.model_dump() | {"revision": 2}),)
        },
        "formal-rule": {
            "choices": (
                *command.choices,
                ApplicabilityChoice(
                    kind=SubjectKind.RULE,
                    id=formal_rule.id,
                    revision=formal_rule.revision,
                    applicability=Applicability.NOT_APPLICABLE,
                    reason="An attempt to override a formal rule",
                ),
            )
        },
        "unresolved": {
            "choices": (
                ApplicabilityChoice(
                    kind=choice.kind,
                    id=choice.id,
                    revision=1,
                    applicability=Applicability.UNRESOLVED,
                ),
            )
        },
    }
    command = ConfirmApplicability.model_validate(command.model_dump() | mutations[failure])
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability",
        json=command.model_dump(mode="json"),
    )
    if failure == "unresolved":
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "needs_input"
        assert response.json()["candidate_digest"] is None
    else:
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "proposal_review_conflict"
    assert (await proposal_api.resources.drafts.get()).version == pending.base_version


async def test_an_old_scope_form_cannot_overwrite_a_new_architect_decision(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
) -> None:
    pending, review, _ = mixed_proposal
    await confirm_scope(proposal_api, pending, review)
    old: ConfirmApplicability = exclude_payroll(review)
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability",
        json=old.model_dump(mode="json"),
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "proposal_review_conflict"


@pytest.mark.parametrize("during_preflight", [False, True])
async def test_new_material_invalidates_the_complete_catalogue_before_scope_write(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    monkeypatch: pytest.MonkeyPatch,
    during_preflight: bool,
) -> None:
    pending, review, _ = mixed_proposal
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.model is not None
    changed: ArchitectureModel = replace(
        current.model,
        requirements=(
            *current.model.requirements,
            replace(current.model.requirements[-1], id=uuid4(), code="New unresolved obligation"),
        ),
    )
    if during_preflight:
        original_load: Callable[
            [ProposalPreflight, int | None, str | None, EntityRevision | None, UUID | None],
            Awaitable[VerifiedProposalBase],
        ] = ProposalPreflight.load

        async def change_after_load(
            preflight: ProposalPreflight,
            expected_version: int | None = None,
            expected_digest: str | None = None,
            requirement_ref: EntityRevision | None = None,
            view_id: UUID | None = None,
        ) -> VerifiedProposalBase:
            base: VerifiedProposalBase = await original_load(
                preflight, expected_version, expected_digest, requirement_ref, view_id
            )
            saved: DraftView = await proposal_api.resources.save_model(changed, current.version)
            assert saved.validation.valid
            return base

        monkeypatch.setattr(ProposalPreflight, "load", change_after_load)
    else:
        saved: DraftView = await proposal_api.resources.save_model(changed, current.version)
        assert saved.validation.valid
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability",
        json=exclude_payroll(review).model_dump(mode="json"),
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] in {"draft_version_conflict", "proposal_base_changed"}
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert (await store.get(pending.proposal_id)).applicability_json is None


async def test_inaccessible_catalogue_never_returns_a_partial_review_or_replays_protected_content(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pending, review, _ = mixed_proposal
    command: ConfirmApplicability = exclude_payroll(review)
    url: str = f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability"
    assert (
        await proposal_api.client.post(url, json=command.model_dump(mode="json"))
    ).status_code == 200

    async def deny(_sources: SourcePinService, *_arguments: object, **_keywords: object) -> None:
        raise PermissionDenied("source_access_denied")

    monkeypatch.setattr(SourcePinService, "verify_source_pins", deny)
    for response in (
        await proposal_api.client.get(url),
        await proposal_api.client.post(url, json=command.model_dump(mode="json")),
    ):
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "source_pin_unverifiable"
        assert "Payroll" not in response.text
        assert review.snapshot_digest not in response.text
        assert "rows" not in response.text


async def test_read_only_actor_can_inspect_but_cannot_confirm_applicability(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pending, review, _ = mixed_proposal
    original_resolve: ResolveTask = TaskContextResolver.resolve

    async def read_only(
        resolver: TaskContextResolver, task_id: UUID, _access: TaskAccess
    ) -> ArchitectureTaskContext:
        task: ArchitectureTaskContext = await original_resolve(resolver, task_id, TaskAccess.READ)
        return replace(task, actor=replace(task.actor, can_write=False))

    monkeypatch.setattr(TaskContextResolver, "resolve", read_only)
    url: str = f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability"
    read: httpx.Response = await proposal_api.client.get(url)
    assert read.status_code == 200, read.text
    assert not read.json()["can_review"]
    response: httpx.Response = await proposal_api.client.post(
        url, json=exclude_payroll(review).model_dump(mode="json")
    )
    assert response.status_code == 403, response.text
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert (await store.get(pending.proposal_id)).applicability_json is None


@pytest.mark.parametrize(
    "field", ["confirm_catalogue", "actor_id", "semantic_reviewed", "reason", "choices"]
)
async def test_malformed_scope_input_does_not_write_a_review(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    field: str,
) -> None:
    pending, review, _ = mixed_proposal
    payload: dict[str, JsonValue] = exclude_payroll(review).model_dump(mode="json")
    if field == "confirm_catalogue":
        payload[field] = 1
    elif field == "actor_id":
        payload[field] = str(uuid4())
    else:
        choice: dict[str, JsonValue] = exclude_payroll(review).choices[0].model_dump(mode="json")
        if field == "semantic_reviewed":
            choice[field] = "true"
        elif field == "reason":
            choice[field] = " "
        else:
            choice["kind"] = "object"
        payload["choices"] = [choice]
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability", json=payload
    )
    assert response.status_code == 422, response.text
    assert any(
        field in str(error["loc"]) or field in error["msg"] for error in response.json()["detail"]
    )
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert (await store.get(pending.proposal_id)).applicability_json is None


async def test_catalogue_edit_after_acceptance_blocks_publication(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
) -> None:
    pending, review, _ = mixed_proposal
    ready: ProposalView = await confirm_scope(proposal_api, pending, review)
    await accept_review(proposal_api, ready)
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.model is not None
    changed: DraftView = await proposal_api.resources.save_model(
        replace(
            current.model,
            objects=tuple(
                replace(item, name=item.name + " changed") for item in current.model.objects
            ),
        ),
        current.version,
    )
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=changed.version,
            expected_head=pending.observed_head,
            reason="A changed candidate must not reuse the architect scope decision.",
        ).model_dump(mode="json"),
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "applicability_review_stale"
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == pending.observed_head
    )


async def test_imported_documentary_check_cannot_impersonate_atomic_acceptance(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
) -> None:
    pending, review, _ = mixed_proposal
    ready: ProposalView = await confirm_scope(proposal_api, pending, review)
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        record: ProposalRecord = await store.get(ready.proposal_id)
    model: ArchitectureModel | None = proposal_api.resources.drafts.codec.decode(
        record.candidate_json or ""
    ).model
    assert model is not None
    imported: DraftView = await proposal_api.resources.save_model(model, ready.base_version)
    assert imported.validation.valid
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=imported.version,
            expected_head=pending.observed_head,
            reason="An imported check has no accepted server certificate.",
        ).model_dump(mode="json"),
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "applicability_review_untrusted"
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == pending.observed_head
    )


async def test_scope_review_is_not_available_in_another_task(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
) -> None:
    pending, review, _ = mixed_proposal
    task: httpx.Response = await proposal_api.client.post(
        f"/api/projects/{proposal_api.resources.binding.project_id}/tasks",
        json={"operation_id": str(uuid4()), "title": "Another architect task"},
    )
    assert task.status_code == 201, task.text
    url: str = f"/api/tasks/{task.json()['task_id']}/proposals/{pending.proposal_id}/applicability"
    for response in (
        await proposal_api.client.get(url),
        await proposal_api.client.post(url, json=exclude_payroll(review).model_dump(mode="json")),
    ):
        assert response.status_code == 404, response.text
        assert "Payroll" not in response.text


@pytest.mark.parametrize("tamper", ["response", "identity", "clear-review", "accepted-review"])
async def test_database_guard_keeps_frozen_input_identity_and_accepted_review_immutable(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    tamper: str,
) -> None:
    pending, review, _ = mixed_proposal
    ready: ProposalView = await confirm_scope(proposal_api, pending, review)
    if tamper == "accepted-review":
        await accept_review(proposal_api, ready)
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        record: ProposalRecord = await store.get(ready.proposal_id)
    changes: dict[str, str | None] = (
        {"response_json": "{}"} if tamper == "response" else {"applicability_json": "{}"}
    )
    if tamper == "identity":
        changes["view_json"] = record.view.model_dump_json().replace(
            record.view.author_name, "Changed author"
        )
    elif tamper == "clear-review":
        changes["applicability_json"] = None
    with pytest.raises(DBAPIError, match="immutable proposal"):
        async with proposal_api.resources.sessions() as session, session.begin():
            await session.execute(
                update(ProposalRow).where(ProposalRow.id == ready.proposal_id).values(**changes)
            )
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert await store.get(ready.proposal_id) == record


async def test_supported_applicable_condition_accepts_after_explicit_semantic_review(
    proposal_api: ApplicabilityHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft, initial = prepared_proposal
    assert draft.model is not None
    _, pin = await saved_source(
        proposal_api, "The sales loader must retain undelivered records until the source recovers."
    )
    requirement: Requirement = Requirement(
        uuid4(),
        1,
        "Deferred sales delivery",
        RequirementCategory.CONSTRAINT,
        pin.quote or "",
        pin.quote or "",
        "needs_review",
        evidence=(pin,),
    )
    changed: DraftView = await proposal_api.resources.save_model(
        replace(
            draft.model,
            requirements=(*draft.model.requirements, requirement),
            sources=(*draft.model.sources, pin),
        ),
        draft.version,
    )
    assert changed.validation.valid
    assert changed.canonical_json is not None
    original_design: Callable[
        [ArchitectureDesignAgent, DesignContext, ModelProfile, ExecutionBudget],
        Awaitable[DesignResponse],
    ] = ArchitectureDesignAgent.design

    async def supported_control(
        agent: ArchitectureDesignAgent,
        context: DesignContext,
        profile: ModelProfile,
        budget: ExecutionBudget,
    ) -> DesignResponse:
        # Controlled generator output, never a production citation repair or model metric.
        response: DesignResponse = await original_design(agent, context, profile, budget)
        assert isinstance(response.result, DesignProposal)
        reference: str = next(
            alias.alias for alias in context.aliases if alias.ref.id == requirement.id
        )
        rationale: DesignClaim = DesignClaim(
            statement=response.result.rationale.statement,
            evidence=(
                *response.result.rationale.evidence,
                DesignCitation(ref=reference, quote=requirement.original_text),
            ),
        )
        return DesignResponse.model_validate(
            response.model_dump()
            | {"result": response.result.model_dump() | {"rationale": rationale.model_dump()}}
        )

    monkeypatch.setattr(ArchitectureDesignAgent, "design", supported_control)
    pending: ProposalView = await submit_and_read(
        proposal_api,
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals",
        StartProposal.model_validate(
            initial.model_dump()
            | {
                "operation_id": uuid4(),
                "expected_version": changed.version,
                "expected_digest": sha256(changed.canonical_json.encode()).hexdigest(),
            }
        ),
    )
    assert pending.status == "needs_input"
    await confirm_applicable(proposal_api, pending, semantic_reviewed=False)
    ready: ProposalView = await confirm_applicable(proposal_api, pending, semantic_reviewed=True)
    assert (await accept_review(proposal_api, ready)).status == "accepted"


async def confirm_applicable(
    api: ApplicabilityHttpCase, pending: ProposalView, *, semantic_reviewed: bool
) -> ProposalView:
    url: str = f"{api.root}/proposals/{pending.proposal_id}/applicability"
    review: ApplicabilityView = ApplicabilityView.model_validate_json(
        (await api.client.get(url)).content
    )
    assert len(review.rows) == 1
    assert review.rows[0].support_problem is None
    row: ApplicabilityChoice = review.rows[0].choice
    command: ConfirmApplicability = ConfirmApplicability(
        operation_id=uuid4(),
        expected_version=review.base_version,
        expected_review_digest=review.review_digest,
        snapshot_digest=review.snapshot_digest,
        confirm_catalogue=True,
        choices=(
            ApplicabilityChoice(
                kind=row.kind,
                id=row.id,
                revision=row.revision,
                applicability=Applicability.APPLICABLE,
                reason="The selected loader owns deferred sales delivery in this synthetic catalogue.",
                semantic_reviewed=semantic_reviewed,
            ),
        ),
    )
    response: httpx.Response = await api.client.post(url, json=command.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    result: ProposalView = ProposalView.model_validate_json(response.content)
    assert result.status == ("ready" if semantic_reviewed else "needs_input"), result.diagnostics
    if not semantic_reviewed:
        assert any("support_semantic_review_required" in issue for issue in result.diagnostics)
    return result


def scope_command(review: ApplicabilityView, applicability: Applicability) -> ConfirmApplicability:
    return ConfirmApplicability.model_validate(
        exclude_payroll(review).model_dump()
        | {
            "choices": tuple(
                ApplicabilityChoice.model_validate(
                    row.choice.model_dump()
                    | {
                        "applicability": applicability,
                        "reason": "Explicit scope judgment.",
                        "semantic_reviewed": False,
                    }
                )
                for row in review.rows
            )
        }
    )


async def assert_scope_unchanged(
    api: ApplicabilityHttpCase, saved: ProposalRecord, rejected: UUID
) -> None:
    store: SqlAlchemyProposalStore
    async with proposal_stores(api.resources.sessions).open() as store:
        assert await store.get(saved.view.proposal_id) == saved
    async with api.resources.sessions() as session:
        assert (
            await session.get(ProposalCommandRow, (api.resources.scope.workspace_id, rejected))
            is None
        )
    assert (await api.resources.drafts.get()).version == saved.view.base_version
    assert (
        await api.resources.repository.read_head(
            api.resources.scope, api.resources.binding.branch_ref or ""
        )
        == saved.view.observed_head
    )


async def test_two_architects_cannot_overwrite_a_newer_needs_input_review(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pending, review, _ = mixed_proposal
    actor: list[str] = ["Architect B"]
    original_resolve: ResolveTask = TaskContextResolver.resolve

    async def resolve(
        resolver: TaskContextResolver, task_id: UUID, access: TaskAccess
    ) -> ArchitectureTaskContext:
        task: ArchitectureTaskContext = await original_resolve(resolver, task_id, access)
        return replace(
            task, actor=replace(task.actor, id=uuid5(task.actor.id, actor[0]), name=actor[0])
        )

    monkeypatch.setattr(TaskContextResolver, "resolve", resolve)
    url: str = f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability"
    newer: httpx.Response = await proposal_api.client.post(
        url, json=scope_command(review, Applicability.APPLICABLE).model_dump(mode="json")
    )
    assert newer.status_code == 200, newer.text
    assert newer.json()["status"] == "needs_input"
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(pending.proposal_id)
    assert saved.applicability_json is not None
    assert '"actor_name":"Architect B"' in saved.applicability_json
    actor[0] = "Architect A"
    stale: ConfirmApplicability = exclude_payroll(review)
    response: httpx.Response = await proposal_api.client.post(
        url, json=stale.model_dump(mode="json")
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "proposal_review_conflict"
    await assert_scope_unchanged(proposal_api, saved, stale.operation_id)


@pytest.mark.parametrize("round_trip", [False, True])
async def test_equal_decisions_and_aba_cannot_reuse_a_stale_form_or_reexecute_a_receipt(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    round_trip: bool,
) -> None:
    pending, review, _ = mixed_proposal
    url: str = f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability"
    first: ConfirmApplicability = scope_command(review, Applicability.UNRESOLVED)
    original: httpx.Response = await proposal_api.client.post(
        url, json=first.model_dump(mode="json")
    )
    assert original.status_code == 200, original.text
    assert original.json()["status"] == "needs_input"
    old_form: ApplicabilityView = ApplicabilityView.model_validate_json(
        (await proposal_api.client.get(url)).content
    )
    for state in (
        (Applicability.APPLICABLE, Applicability.UNRESOLVED)
        if round_trip
        else (Applicability.UNRESOLVED,)
    ):
        current: ApplicabilityView = ApplicabilityView.model_validate_json(
            (await proposal_api.client.get(url)).content
        )
        response: httpx.Response = await proposal_api.client.post(
            url, json=scope_command(current, state).model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "needs_input"
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(pending.proposal_id)
    stale: ConfirmApplicability = exclude_payroll(old_form)
    response = await proposal_api.client.post(url, json=stale.model_dump(mode="json"))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "proposal_review_conflict"
    await assert_scope_unchanged(proposal_api, saved, stale.operation_id)
    assert (
        ApplicabilityView.model_validate_json(
            (await proposal_api.client.get(url)).content
        ).review_digest
        != old_form.review_digest
    )
    response = await proposal_api.client.post(url, json=first.model_dump(mode="json"))
    assert response.status_code == 200
    assert response.json() == original.json()
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert await store.get(pending.proposal_id) == saved


@pytest.mark.parametrize("equal", [False, True])
async def test_concurrent_needs_input_reviews_compare_change_identity_under_the_lock(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
    equal: bool,
) -> None:
    pending, review, _ = mixed_proposal
    commands: tuple[ConfirmApplicability, ConfirmApplicability] = (
        scope_command(review, Applicability.UNRESOLVED),
        scope_command(review, Applicability.UNRESOLVED if equal else Applicability.APPLICABLE),
    )
    responses: list[httpx.Response] = await asyncio.gather(
        *(
            proposal_api.client.post(
                f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability",
                json=command.model_dump(mode="json"),
            )
            for command in commands
        )
    )
    assert sorted(response.status_code for response in responses) == [200, 409], [
        r.text for r in responses
    ]
    winner: int = next(
        index for index, response in enumerate(responses) if response.status_code == 200
    )
    assert responses[winner].json()["status"] == "needs_input"
    assert responses[1 - winner].json()["code"] == "proposal_review_conflict"
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(pending.proposal_id)
    assert saved.applicability_json is not None
    assert (
        REVIEW.validate_json(saved.applicability_json).audit.operation_id
        == commands[winner].operation_id
    )
    await assert_scope_unchanged(proposal_api, saved, commands[1 - winner].operation_id)
