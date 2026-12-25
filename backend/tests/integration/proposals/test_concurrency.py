import asyncio
from collections.abc import Sequence
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.proposal_http import ProposalHttpCase
from backend.test_helpers.proposals import (
    proposal_record,
    proposal_stores,
    ready_record,
)
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.proposal_models import ProposalCommand
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_concurrent_decisions_share_workspace_operation_namespace(
    proposal_api: ProposalHttpCase,
) -> None:
    records: tuple[ProposalRecord, ProposalRecord] = (
        ready_record(proposal_record(proposal_api.chat_id)),
        ready_record(proposal_record(proposal_api.chat_id)),
    )
    record: ProposalRecord
    for record in records:
        await proposal_api.save(record)
    operation_id: UUID = uuid4()
    commands: tuple[ProposalCommand, ProposalCommand] = (
        ProposalCommand(
            operation_id=operation_id,
            expected_version=7,
            expected_review_digest="f" * 64,
            reason="First reason",
        ),
        ProposalCommand(
            operation_id=operation_id,
            expected_version=7,
            expected_review_digest="f" * 64,
            reason="Different reason",
        ),
    )

    responses: Sequence[httpx.Response] = await asyncio.gather(
        proposal_api.reject(records[0], commands[0]), proposal_api.reject(records[1], commands[1])
    )

    assert sorted(response.status_code for response in responses) == [200, 409]
    assert (
        next(response.json()["code"] for response in responses if response.status_code == 409)
        == "proposal_operation_conflict"
    )
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: list[ProposalRecord] = [
            await store.get(record.view.proposal_id) for record in records
        ]
    assert sorted(record.view.status for record in saved) == ["ready", "rejected"]


async def test_reject_and_revise_race_commits_one_terminal_outcome(
    proposal_api: ProposalHttpCase,
) -> None:
    parent: ProposalRecord = ready_record(proposal_record(proposal_api.chat_id))
    await proposal_api.save(parent)
    child: ProposalRecord = proposal_record(
        proposal_api.chat_id,
        command=parent.scoped_command.model_copy(
            update={
                "operation_id": uuid4(),
                "parent_proposal_id": parent.view.proposal_id,
                "feedback": "Compare independent worker maintenance.",
            }
        ),
    )
    reject: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=7,
        expected_review_digest="f" * 64,
        reason="Do not make this assignment.",
    )

    results: Sequence[httpx.Response | BaseException | None] = await asyncio.gather(
        proposal_api.save(child), proposal_api.reject(parent, reject), return_exceptions=True
    )

    response: httpx.Response = next(item for item in results if isinstance(item, httpx.Response))
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        persisted: ProposalRecord = await store.get(parent.view.proposal_id)
        if response.status_code == 200:
            assert persisted.view.status == "rejected"
            error: BaseException = next(item for item in results if isinstance(item, BaseException))
            assert isinstance(error, ArchitectureFailure)
            assert error.code == "proposal_state_conflict"
            assert await store.messages(proposal_api.chat_id) == (parent.view.message_id,)
        else:
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "proposal_state_conflict"
            assert persisted.view.status == "superseded"
            assert (
                await store.get(child.view.proposal_id)
            ).scoped_command.feedback == "Compare independent worker maintenance."
            assert set(await store.messages(proposal_api.chat_id)) == {
                parent.view.message_id,
                child.view.message_id,
            }


async def test_cancel_and_finish_race_preserves_winning_result(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    await proposal_api.save(record)
    command: ProposalCommand = ProposalCommand(operation_id=uuid4(), expected_version=7)

    async def finish() -> bool:
        store: SqlAlchemyProposalStore
        async with proposal_stores(proposal_api.resources.sessions).open() as store:
            return await store.finish(ready_record(record))

    results: tuple[httpx.Response, bool] = await asyncio.gather(
        proposal_api.client.post(
            f"{proposal_api.root}/proposals/{record.view.proposal_id}/cancel",
            json=command.model_dump(mode="json"),
        ),
        finish(),
    )

    response: httpx.Response = results[0]
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        persisted: ProposalRecord = await store.get(record.view.proposal_id)
        if results[1]:
            assert persisted == ready_record(record)
            assert response.status_code == 409, response.text
            assert response.json()["code"] in {
                "proposal_state_conflict",
                "proposal_review_conflict",
            }
        else:
            assert response.status_code == 200, response.text
            assert persisted.view.status == "cancelled"
            assert persisted.candidate_json is None
            assert persisted.response_json is None
