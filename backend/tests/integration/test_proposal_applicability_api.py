import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import JsonValue
from sqlalchemy import update
from sqlalchemy.exc import DBAPIError

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposals import proposal_stores
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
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
    ProposalChoices,
    ProposalCommand,
    ProposalRequirement,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.publication_models import PublishDraft
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.di.architecture import TaskContextResolver
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.persistence.proposals.models import ProposalRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from tools.design_demo import import_analysis, install_catalogue

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass
class ApplicabilityHttpCase:
    resources: PublicationResources
    client: httpx.AsyncClient
    chat_id: UUID

    @property
    def root(self) -> str:
        return f"/api/tasks/{self.resources.binding.task_id}"


@pytest.fixture(name="proposal_api")
async def applicability_api_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[ApplicabilityHttpCase]:
    monkeypatch.setenv("SAA_LLM__MODEL", "fake-chat")
    monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
    monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "4096")
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        response: httpx.Response = await client.post(
            "/api/chats", json={"title": "Applicability API"}
        )
        assert response.status_code == 201, response.text
        yield ApplicabilityHttpCase(resources, client, UUID(response.json()["id"]))


@pytest.fixture(name="prepared_proposal")
async def prepared_proposal_fixture(
    proposal_api: ApplicabilityHttpCase,
) -> tuple[DraftView, StartProposal]:
    draft: DraftView = await install_catalogue(
        proposal_api.client, await import_analysis(proposal_api.client, 15)
    )
    response: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposal-choices"
    )
    assert response.status_code == 200, response.text
    choices: ProposalChoices = ProposalChoices.model_validate_json(response.content)
    requirement: ProposalRequirement = next(
        item for item in choices.requirements if item.code == "R-01"
    )
    return draft, StartProposal(
        operation_id=uuid4(),
        request_text="Assign daily sales ingestion and compare alternatives.",
        expected_version=choices.base_version,
        expected_digest=choices.base_digest,
        expected_base_head=choices.base_head,
        expected_observed_head=choices.observed_head,
        requirement_id=requirement.id,
        requirement_revision=requirement.revision,
        view_id=choices.views[0].id,
        confirm_evidence=True,
    )


async def saved_source(
    case: ApplicabilityHttpCase, text: str
) -> tuple[DocumentVersionView, SourcePin]:
    uploaded: httpx.Response = await case.client.post(
        "/api/documents",
        params={"operation_id": str(uuid4()), "filename": "payroll.txt"},
        content=text.encode(),
        headers={"Content-Type": "text/plain"},
    )
    assert uploaded.status_code == 201, uploaded.text
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    documents: DocumentService = await case.resources.app.state.dishka_container.get(
        DocumentService
    )
    parsed: ParsedDocument = await documents.get_parsed_document(version.version_id)
    pin: SourcePin = SourcePin(
        evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            parsed.fragments[0].fragment_id,
            parsed.fragments[0].locator,
            text,
        ),
        version.file_id,
        version.version_id,
        version.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=parsed.parser_version,
        parse_digest=parse_digest(parsed),
        fragment_id=parsed.fragments[0].fragment_id,
        locator=parsed.fragments[0].locator,
        quote=text,
        evidence_status=EvidenceStatus.VERIFIED,
    )
    return version, pin


async def submit_and_read(
    api: ApplicabilityHttpCase, chat_url: str, command: StartProposal
) -> ProposalView:
    response: httpx.Response = await api.client.post(chat_url, json=command.model_dump(mode="json"))
    assert response.status_code == 202, response.text
    proposal_id: str = response.json()["proposal_id"]
    async with asyncio.timeout(10):
        while True:
            response = await api.client.get(f"{api.root}/proposals/{proposal_id}")
            assert response.status_code == 200, response.text
            result: ProposalView = ProposalView.model_validate_json(response.content)
            if result.status != "running":
                return result
            await asyncio.sleep(0.02)


@pytest.fixture(name="mixed_proposal")
async def mixed_proposal_fixture(
    proposal_api: ApplicabilityHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
) -> tuple[ProposalView, ApplicabilityView, DocumentVersionView]:
    draft, initial = prepared_proposal
    assert draft.model is not None
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await saved_source(
        proposal_api, "Payroll records must be retained for seven years."
    )
    requirement: Requirement = Requirement(
        uuid4(),
        1,
        "Payroll retention",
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
    assert changed.validation.valid, changed.validation.issues
    assert changed.canonical_json is not None
    start: StartProposal = StartProposal.model_validate(
        initial.model_dump()
        | {
            "operation_id": uuid4(),
            "expected_version": changed.version,
            "expected_digest": sha256(changed.canonical_json.encode()).hexdigest(),
        }
    )
    pending: ProposalView = await submit_and_read(
        proposal_api, f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals", start
    )
    assert pending.status == "needs_input", pending.diagnostics
    response: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{pending.proposal_id}/applicability"
    )
    assert response.status_code == 200, response.text
    review: ApplicabilityView = ApplicabilityView.model_validate_json(response.content)
    assert len(review.rows) == 1
    assert review.rows[0].id == requirement.id
    assert review.rows[0].choice.applicability == Applicability.UNRESOLVED
    return pending, review, version


def exclude_payroll(review: ApplicabilityView) -> ConfirmApplicability:
    return ConfirmApplicability(
        operation_id=uuid4(),
        expected_version=review.base_version,
        snapshot_digest=review.snapshot_digest,
        expected_review_digest=review.review_digest,
        confirm_catalogue=True,
        choices=tuple(
            ApplicabilityChoice(
                kind=row.kind,
                id=row.id,
                revision=row.revision,
                applicability=Applicability.NOT_APPLICABLE,
                reason="Payroll retention does not apply to the sales ingestion assignment.",
            )
            for row in review.rows
        ),
    )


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


async def confirm_scope(
    api: ApplicabilityHttpCase, pending: ProposalView, review: ApplicabilityView
) -> ProposalView:
    command: ConfirmApplicability = exclude_payroll(review)
    url: str = f"{api.root}/proposals/{pending.proposal_id}/applicability"
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        api.client.post(url, json=command.model_dump(mode="json")),
        api.client.post(url, json=command.model_dump(mode="json")),
    )
    assert responses[0].status_code == responses[1].status_code == 200, [r.text for r in responses]
    assert responses[0].json() == responses[1].json()
    ready: ProposalView = ProposalView.model_validate_json(responses[0].content)
    assert ready.status == "ready", ready.diagnostics
    assert ready.candidate_digest
    assert (await api.resources.drafts.get()).version == pending.base_version
    durable: ApplicabilityView = ApplicabilityView.model_validate_json(
        (await api.client.get(url)).content
    )
    assert durable.actor_name == api.resources.actor.name
    assert durable.decided_at is not None
    assert durable.rows[0].choice == command.choices[0]
    return ready


async def accept_review(api: ApplicabilityHttpCase, ready: ProposalView) -> ProposalView:
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=ready.base_version,
        expected_review_digest=ready.review_digest,
    )
    url: str = f"{api.root}/proposals/{ready.proposal_id}/accept"
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        api.client.post(url, json=command.model_dump(mode="json")),
        api.client.post(url, json=command.model_dump(mode="json")),
    )
    assert responses[0].status_code == responses[1].status_code == 200, [r.text for r in responses]
    assert responses[0].json() == responses[1].json()
    accepted: ProposalView = ProposalView.model_validate_json(responses[0].content)
    assert accepted.status == "accepted", accepted.diagnostics
    assert accepted.accepted_version == ready.base_version + 1
    return accepted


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
        original_load = ProposalPreflight.load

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
    original_resolve = TaskContextResolver.resolve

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
    original_design = ArchitectureDesignAgent.design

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
            evidence=[
                *response.result.rationale.evidence,
                DesignCitation(ref=reference, quote=requirement.original_text),
            ],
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
