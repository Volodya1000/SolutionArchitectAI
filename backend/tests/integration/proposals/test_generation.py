import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Final, Protocol
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import BaseModel

from backend.test_helpers.proposal_http import ProposalHttpCase
from backend.test_helpers.proposals import proposal_stores
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalReceipt,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.publication_models import PublishDraft
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.infrastructure.concurrency.proposal_executor import (
    AsyncioProposalExecutor,
)
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.mark.parametrize("publish_during_preparation", [False, True])
async def test_publication_of_same_draft_invalidates_confirmed_head_before_dispatch(
    proposal_api: ProposalHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
    monkeypatch: pytest.MonkeyPatch,
    publish_during_preparation: bool,
) -> None:
    draft: DraftView
    command: StartProposal
    draft, command = prepared_proposal
    assert command.expected_observed_head is not None
    publication: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=draft.version,
        expected_head=command.expected_observed_head,
        reason="Publish the draft whose picker is already open",
    )
    dispatched: list[UUID] = []

    def observe_dispatch(
        _executor: AsyncioProposalExecutor,
        proposal_id: UUID,
        _operation: Callable[[], Awaitable[None]],
    ) -> None:
        dispatched.append(proposal_id)

    monkeypatch.setattr(AsyncioProposalExecutor, "submit", observe_dispatch)
    if publish_during_preparation:
        original_load: Callable[
            [ProposalPreflight, int, str, EntityRevision, UUID], Awaitable[VerifiedProposalBase]
        ] = ProposalPreflight.load

        async def publish_after_load(
            preflight: ProposalPreflight,
            *arguments: *tuple[int, str, EntityRevision, UUID],
        ) -> VerifiedProposalBase:
            base: VerifiedProposalBase = await original_load(preflight, *arguments)
            await proposal_api.resources.publish(publication)
            return base

        monkeypatch.setattr(ProposalPreflight, "load", publish_after_load)
    else:
        await proposal_api.resources.publish(publication)

    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals",
        json=command.model_dump(mode="json"),
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "proposal_base_changed"
    assert not dispatched
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.version == draft.version
    assert current.canonical_json == draft.canonical_json
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        != command.expected_observed_head
    )


class InvokeModel(Protocol):
    async def __call__[T: BaseModel](
        self, model: LangChainStructuredModel, request: StructuredRequest, schema: type[T], /
    ) -> StructuredResponse[T]: ...


async def test_revision_sends_actual_previous_choice_and_alternative_to_model(
    proposal_api: ProposalHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    command: StartProposal = prepared_proposal[1]
    messages: list[str] = []
    original_invoke: InvokeModel = LangChainStructuredModel.invoke

    async def capture_invoke[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        messages.append(request.messages[-1].content)
        return await original_invoke(model, request, schema)

    monkeypatch.setattr(LangChainStructuredModel, "invoke", capture_invoke)
    chat_url: str = f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals"
    parent: ProposalView = await submit_and_read(proposal_api, chat_url, command)
    assert parent.status == "ready", parent.diagnostics
    feedback: str = "Why did you prefer the proposed component to the previous alternative?"
    correction: StartProposal = StartProposal.model_validate(
        {
            **command.model_dump(),
            "operation_id": uuid4(),
            "parent_proposal_id": parent.proposal_id,
            "feedback": feedback,
        }
    )
    child: ProposalView = await submit_and_read(proposal_api, chat_url, correction)

    assert child.status == "ready", child.diagnostics
    assert child.parent_proposal_id == parent.proposal_id
    assert len(messages) == 2
    previous: dict[str, object] = json.loads(messages[-1])["previous_proposal"]
    assert previous["architect_comment"] == feedback
    assert previous["rationale"] == parent.rationale
    assert previous["alternative"] == parent.alternative
    assert "Загрузчик продаж" in json.dumps(previous["choice"], ensure_ascii=False)
    assert previous["changes"]
    assert previous["grounds"]


async def submit_and_read(
    api: ProposalHttpCase, chat_url: str, command: StartProposal
) -> ProposalView:
    response: httpx.Response = await api.client.post(chat_url, json=command.model_dump(mode="json"))
    assert response.status_code == 202, response.text
    receipt: ProposalReceipt = ProposalReceipt.model_validate_json(response.content)
    assert receipt.chat_id == api.chat_id
    url: str = f"{api.root}/proposals/{receipt.proposal_id}"
    async with asyncio.timeout(10):
        while True:
            response = await api.client.get(url)
            assert response.is_success, response.text
            result: ProposalView = ProposalView.model_validate_json(response.content)
            if result.status != "running":
                return result
            await asyncio.sleep(0.02)


async def test_supported_candidate_accepts_atomically_then_publishes_separately(
    proposal_api: ProposalHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
) -> None:
    start: StartProposal = prepared_proposal[1]
    ready: ProposalView = await submit_and_read(
        proposal_api, f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals", start
    )
    assert ready.status == "ready", ready.diagnostics
    assert ready.diff
    before: str = await proposal_api.resources.repository.read_head(
        proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
    )
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=ready.base_version,
        expected_review_digest=ready.review_digest,
    )
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        proposal_api.client.post(
            f"{proposal_api.root}/proposals/{ready.proposal_id}/accept",
            json=command.model_dump(mode="json"),
        ),
        proposal_api.client.post(
            f"{proposal_api.root}/proposals/{ready.proposal_id}/accept",
            json=command.model_dump(mode="json"),
        ),
    )
    assert responses[0].status_code == responses[1].status_code == 200
    assert responses[0].json() == responses[1].json()
    accepted: ProposalView = ProposalView.model_validate_json(responses[0].content)
    assert accepted.status == "accepted"
    assert accepted.accepted_version == ready.base_version + 1
    assert accepted.accepted_digest == ready.candidate_digest
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(ready.proposal_id)
        assert saved.view == accepted
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.version == ready.base_version + 1
    assert current.canonical_json == saved.candidate_json
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == before
    )
    publication: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=current.version,
            expected_head=before,
            reason="Publish the separately accepted supported candidate.",
        ).model_dump(mode="json"),
    )
    assert publication.status_code == 200, publication.text
    published_head: str = publication.json()["commit_sha"]
    assert published_head != before
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == published_head
    )
    published: Revision = await proposal_api.resources.repository.read_revision(
        proposal_api.resources.scope, published_head
    )
    assert current.model is not None
    assert published.model.objects == current.model.objects
    assert published.model.decisions == current.model.decisions
    replay: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{ready.proposal_id}/accept",
        json=command.model_dump(mode="json"),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json() == responses[0].json()
    assert (await proposal_api.resources.drafts.get()).version == current.version
