from collections.abc import AsyncGenerator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposal_http import ProposalHttpCase
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalRequirement,
    StartProposal,
)
from tools.design_demo import import_analysis, install_catalogue


@pytest.fixture(name="proposal_api")
async def proposal_api_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[ProposalHttpCase]:
    monkeypatch.setenv("SAA_LLM__MODEL", "fake-chat")
    monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
    monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "4096")
    resources: PublicationResources
    client: httpx.AsyncClient
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        response: httpx.Response = await client.post("/api/chats", json={"title": "Proposal API"})
        assert response.status_code == 201, response.text
        chat: ChatView = ChatView.model_validate_json(response.content)
        yield ProposalHttpCase(resources, client, chat.id, tmp_path / "files")


@pytest.fixture(name="prepared_proposal")
async def prepared_proposal_fixture(
    proposal_api: ProposalHttpCase,
) -> tuple[DraftView, StartProposal]:
    draft: DraftView = await install_catalogue(
        proposal_api.client, await import_analysis(proposal_api.client, 15)
    )
    response: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposal-choices"
    )
    assert response.is_success, response.text
    choices: ProposalChoices = ProposalChoices.model_validate_json(response.content)
    requirement: ProposalRequirement = next(
        item for item in choices.requirements if item.code == "R-01"
    )
    return draft, StartProposal(
        operation_id=uuid4(),
        request_text="Who should own daily ingestion? Explain the alternative.",
        expected_version=choices.base_version,
        expected_digest=choices.base_digest,
        expected_base_head=choices.base_head,
        expected_observed_head=choices.observed_head,
        requirement_id=requirement.id,
        requirement_revision=requirement.revision,
        view_id=choices.views[0].id,
        confirm_evidence=True,
    )
