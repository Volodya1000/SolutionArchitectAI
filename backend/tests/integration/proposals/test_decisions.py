from dataclasses import replace
from typing import Final
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.proposal_http import ProposalHttpCase
from backend.test_helpers.proposals import (
    proposal_record,
    proposal_stores,
    ready_record,
)
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalStatus,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
from solution_architect_ai.persistence.models import MessageRow
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_reject_replays_exact_receipt_without_draft_or_git_change(
    proposal_api: ProposalHttpCase,
) -> None:
    ready: ProposalRecord = ready_record(proposal_record(proposal_api.chat_id))
    await proposal_api.save(ready)
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=7,
        expected_review_digest="f" * 64,
        reason="Keep ingestion separate from customer queries.",
    )
    head: str = await proposal_api.resources.repository.read_head(
        proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
    )

    first: httpx.Response = await proposal_api.reject(ready, command)
    replay: httpx.Response = await proposal_api.reject(ready, command)

    assert first.status_code == replay.status_code == 200, (first.text, replay.text)
    assert first.json() == replay.json()
    assert first.json() == {
        "proposal_id": str(ready.view.proposal_id),
        "chat_id": str(proposal_api.chat_id),
        "parent_proposal_id": None,
        "status": "rejected",
    }
    card: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{ready.view.proposal_id}"
    )
    assert card.json()["reason"] == "Keep ingestion separate from customer queries."
    assert card.json()["decision_actor_id"] == str(proposal_api.resources.actor.id)
    assert card.json()["decision_actor_name"] == proposal_api.resources.actor.name
    assert card.json()["decided_at"] is not None
    assert card.json()["actions"] == []
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(ready.view.proposal_id)
        assert saved == replace(
            ready,
            state=ProposalState.from_view(
                ready.view.model_copy(
                    update={
                        "status": ProposalStatus.REJECTED,
                        "reason": command.reason,
                        "decision_actor_id": proposal_api.resources.actor.id,
                        "decision_actor_name": proposal_api.resources.actor.name,
                        "decided_at": saved.view.decided_at,
                    }
                )
            ),
        )
    session: AsyncSession
    async with proposal_api.resources.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ArchitectureRevisionRow)) == 0
        assert await session.scalar(select(func.count()).select_from(ProposalCommandRow)) == 2
        assert await session.scalar(select(func.count()).select_from(MessageRow)) == 1
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == head
    )


@pytest.mark.parametrize("bad_review", [False, True])
async def test_rejected_command_leaves_candidate_and_journal_unchanged(
    proposal_api: ProposalHttpCase, bad_review: bool
) -> None:
    ready: ProposalRecord = ready_record(proposal_record(proposal_api.chat_id))
    await proposal_api.save(ready)
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=ready.view.base_version,
        expected_review_digest="0" * 64 if bad_review else ready.view.review_digest,
        reason="Review supporting evidence" if bad_review else None,
    )
    response: httpx.Response = await proposal_api.reject(ready, command)
    expected: tuple[int, str, str] = (
        (409, "proposal_review_conflict", "Откройте точную карточку предложения ещё раз")
        if bad_review
        else (422, "proposal_reason_required", "Укажите причину отклонения")
    )
    assert response.status_code == expected[0], response.text
    assert response.json() == {"code": expected[1], "message": expected[2]}
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert await store.get(ready.view.proposal_id) == ready
        assert await store.replay(command.operation_id, "0" * 64) is None


async def test_cancel_survives_reload_and_late_finish_cannot_revive_card(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    await proposal_api.save(record)
    command: ProposalCommand = ProposalCommand(operation_id=uuid4(), expected_version=7)
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{record.view.proposal_id}/cancel",
        json=command.model_dump(mode="json"),
    )
    assert response.status_code == 200, response.text
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert not await store.finish(ready_record(record))
    reloaded: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{record.view.proposal_id}"
    )
    assert reloaded.status_code == 200, reloaded.text
    assert reloaded.json()["status"] == "cancelled"
    assert reloaded.json()["candidate_digest"] is None
    assert reloaded.json()["diff"] == []
