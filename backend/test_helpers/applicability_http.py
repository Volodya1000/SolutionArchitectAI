"""Real HTTP/PostgreSQL/Git preparation shared by applicability regressions."""

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalCommand,
    ProposalRequirement,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.requirements import (
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from tools.design_demo import import_analysis, install_catalogue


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
