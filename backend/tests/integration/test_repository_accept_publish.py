"""A proposal accept is visible in repository history before an explicit Git write."""

from typing import Final
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.applicability_http import (
    ApplicabilityHttpCase,
    accept_review,
    applicability_api_fixture,
    prepared_proposal_fixture,
    submit_and_read,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    RepositoryHistory,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)

__all__: Final[tuple[str, ...]] = ("applicability_api_fixture", "prepared_proposal_fixture")
pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_accept_then_explicit_publication_and_lost_response_replay(
    proposal_api: ApplicabilityHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
) -> None:
    ready: ProposalView = await submit_and_read(
        proposal_api,
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals",
        prepared_proposal[1],
    )
    assert ready.status == "ready", ready.diagnostics
    accepted: ProposalView = await accept_review(proposal_api, ready)
    root: str = f"{proposal_api.root}/architecture"
    before: RepositoryHistory = RepositoryHistory.model_validate_json(
        (await proposal_api.client.get(f"{root}/history")).content
    )
    assert before.status.draft_version == accepted.accepted_version
    assert before.drafts[0].model_digest == accepted.accepted_digest
    assert before.status.binding.head_sha == before.status.observed_head
    assert before.status.observed_head == before.observed_main_head
    assert before.publications == ()
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "draft_version": accepted.accepted_version,
        "expected_head": before.status.observed_head,
        "reason": "Явно публикуем принятое назначение ответственности",
    }
    published: httpx.Response = await proposal_api.client.post(f"{root}/publications", json=command)
    assert published.status_code == 200, published.text
    replay: httpx.Response = await proposal_api.client.post(f"{root}/publications", json=command)
    assert replay.json() == published.json()
    after: RepositoryHistory = RepositoryHistory.model_validate_json(
        (await proposal_api.client.get(f"{root}/history")).content
    )
    assert after.observed_main_head == before.observed_main_head
    assert after.status.observed_head == published.json()["commit_sha"]
    assert len(after.publications) == 1
    assert after.publications[0].reason == command["reason"]
    assert after.publications[0].operation.outcome == "succeeded"
    assert after.publications[0].operation.expected_head == command["expected_head"]
