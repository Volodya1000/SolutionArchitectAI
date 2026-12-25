from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.proposal_http import ProposalHttpCase
from backend.test_helpers.proposals import (
    WORKSPACE,
    proposal_record,
    proposal_stores,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    command_digest,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalStatus,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.persistence.models import ChatRow, MessageRow
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_index_links_exact_card_message_and_ignores_ordinary_text(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    await proposal_api.save(record)
    ordinary_id: UUID = uuid4()
    other_chat: UUID = uuid4()
    session: AsyncSession
    async with proposal_api.resources.sessions() as session, session.begin():
        session.add(
            MessageRow(
                id=ordinary_id,
                chat_id=proposal_api.chat_id,
                role="assistant",
                content="Предложение изменения архитектуры",
                position=2,
                incomplete=False,
            )
        )
        session.add(ChatRow(id=other_chat, task_id=record.view.task_id, title="Other indexed chat"))
    other: ProposalRecord = proposal_record(other_chat)
    await proposal_api.save(other)
    index: httpx.Response = await proposal_api.client.get(f"{proposal_api.root}/proposals")
    assert index.status_code == 200, index.text
    assert index.headers["cache-control"] == "private, no-store"
    assert index.json() == [
        {
            "proposal_id": str(item.view.proposal_id),
            "task_id": str(item.view.task_id),
            "chat_id": str(item.view.chat_id),
            "parent_proposal_id": None,
            "request_text": item.view.request_text,
            "status": "running",
            "base_version": 7,
            "base_digest": "a" * 64,
            "requirement": item.view.requirement.model_dump(mode="json"),
            "created_at": item.view.created_at.isoformat().replace("+00:00", "Z"),
        }
        for item in (other, record)
    ]

    response: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals"
    )

    assert response.status_code == 200, response.text
    assert response.json() == [str(record.view.message_id)]
    snapshot: httpx.Response = await proposal_api.client.get(f"/api/chats/{proposal_api.chat_id}")
    assert snapshot.status_code == 200, snapshot.text
    assert [item["id"] for item in snapshot.json()["messages"]] == [
        str(record.view.message_id),
        str(ordinary_id),
    ]
    card: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{record.view.message_id}"
    )
    assert card.status_code == 200, card.text
    assert card.json()["message_id"] == str(record.view.message_id)
    assert card.json()["chat_id"] == str(proposal_api.chat_id)
    assert (
        card.json()["request_text"] == "Assign daily sales ingestion and compare a separate worker."
    )


async def test_legacy_start_and_decision_journal_replay_only_the_safe_receipt(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    actor_id: UUID = proposal_api.resources.actor.id
    task_id: UUID = proposal_api.resources.binding.task_id
    start_digest: str = command_digest(
        actor_id, task_id, proposal_api.chat_id, "start", record.command
    )
    cancel: ProposalCommand = ProposalCommand(
        operation_id=uuid4(), expected_version=record.view.base_version
    )
    cancel_digest: str = command_digest(
        actor_id, task_id, proposal_api.chat_id, f"cancel/{record.view.proposal_id}", cancel
    )
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        await store.claim(record, start_digest)
        store.session.add(
            ProposalCommandRow(
                workspace_id=WORKSPACE,
                operation_id=cancel.operation_id,
                proposal_id=record.view.proposal_id,
                action="cancel",
                payload_digest=cancel_digest,
                receipt_json=record.view.with_status(ProposalStatus.CANCELLED).model_dump_json(),
            )
        )

    start: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals",
        json=record.command.model_dump(
            mode="json", exclude={"expected_base_head", "expected_observed_head"}
        ),
    )
    cancelled: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{record.view.proposal_id}/cancel",
        json=cancel.model_dump(mode="json"),
    )

    common: dict[str, object] = {
        "proposal_id": str(record.view.proposal_id),
        "chat_id": str(proposal_api.chat_id),
        "parent_proposal_id": None,
    }
    assert start.status_code == 202, start.text
    assert start.json() == {**common, "status": "running"}
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {**common, "status": "cancelled"}
