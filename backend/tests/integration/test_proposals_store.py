import asyncio
from collections.abc import Awaitable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Final
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.proposals import proposal_record, proposal_stores, ready_record
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    recover_proposals,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalDelta,
    ProposalReceipt,
    ProposalStatus,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.persistence.models import ChatRow, MessageRow, TaskRow, WorkspaceRow
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow, ProposalRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="proposal_chat")
async def proposal_chat_fixture(analysis_sessions: async_sessionmaker[AsyncSession]) -> UUID:
    chat_id: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        session.add(ChatRow(id=chat_id, task_id=DEFAULT_TASK_ID, title="Proposal storage"))
    return chat_id


async def claim(
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore], record: ProposalRecord, digest: str
) -> tuple[ProposalReceipt, bool]:
    store: SqlAlchemyProposalStore
    async with context.open() as store:
        return await store.claim(record, digest)


async def test_concurrent_claim_replays_one_durable_attempt_and_exact_inputs(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    retry: ProposalRecord = proposal_record(proposal_chat, command=record.scoped_command)
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)

    results: Sequence[tuple[ProposalReceipt, bool]] = await asyncio.gather(
        claim(context, record, "1" * 64), claim(context, retry, "1" * 64)
    )

    assert sorted(created for _, created in results) == [False, True]
    winner: ProposalReceipt = next(view for view, created in results if created)
    assert [view for view, _ in results] == [winner, winner]
    expected: ProposalRecord = record if winner.proposal_id == record.view.proposal_id else retry
    store: SqlAlchemyProposalStore
    async with context.open() as store:
        assert await store.get(winner.proposal_id) == expected
        assert await store.replay(record.command.operation_id, "1" * 64) == winner
    session: AsyncSession
    async with analysis_sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProposalRow)) == 1
        assert await session.scalar(select(func.count()).select_from(ProposalCommandRow)) == 1
        messages: list[MessageRow] = list(await session.scalars(select(MessageRow)))
        assert [
            (row.id, row.chat_id, row.role, row.position, row.incomplete) for row in messages
        ] == [(winner.proposal_id, proposal_chat, "assistant", 1, False)]


async def test_workspace_operation_namespace_conflicts_across_chats_without_extra_rows(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    other_chat: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        session.add(ChatRow(id=other_chat, task_id=DEFAULT_TASK_ID, title="Other proposal chat"))
    first: ProposalRecord = proposal_record(proposal_chat)
    second: ProposalRecord = proposal_record(
        other_chat,
        command=first.scoped_command.model_copy(
            update={"request_text": "Different architecture request"}
        ),
    )
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)
    operations: tuple[Awaitable[tuple[ProposalReceipt, bool]], ...] = (
        claim(context, first, "1" * 64),
        claim(context, second, "2" * 64),
    )

    results: list[tuple[ProposalReceipt, bool] | BaseException] = await asyncio.gather(
        *operations, return_exceptions=True
    )

    failures: list[BaseException] = [item for item in results if isinstance(item, BaseException)]
    assert len(failures) == 1
    assert isinstance(failures[0], ArchitectureFailure)
    assert failures[0].code == "proposal_operation_conflict"
    async with analysis_sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProposalRow)) == 1
        assert await session.scalar(select(func.count()).select_from(MessageRow)) == 1
        assert await session.scalar(select(func.count()).select_from(ProposalCommandRow)) == 1


async def test_task_and_chat_isolation_hides_attempts_in_shared_workspace(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    await claim(proposal_stores(analysis_sessions), record, "1" * 64)
    neighbor_task: UUID = uuid4()
    neighbor_chat: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        owner: TaskRow | None = await session.get(TaskRow, DEFAULT_TASK_ID)
        assert owner is not None
        session.add(
            TaskRow(
                id=neighbor_task,
                project_id=owner.project_id,
                repository_id=owner.repository_id,
                title="Neighbor proposal task",
            )
        )
        await session.flush()
        session.add(
            ChatRow(id=neighbor_chat, task_id=neighbor_task, title="Neighbor proposal chat")
        )
    store: SqlAlchemyProposalStore
    async with proposal_stores(
        analysis_sessions, ActorContext.local(neighbor_task)
    ).open() as store:
        assert await store.index() == ()
        assert await store.messages(neighbor_chat) == ()
        with pytest.raises(Missing, match="proposal"):
            await store.get(record.view.proposal_id)
        with pytest.raises(Missing, match="proposal"):
            await store.replay(record.command.operation_id, "1" * 64)
        with pytest.raises(Missing, match="chat"):
            await store.messages(proposal_chat)


async def test_read_only_actor_cannot_claim_or_write_decision(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    await claim(proposal_stores(analysis_sessions), record, "1" * 64)
    actor: ActorContext = replace(ActorContext.local(DEFAULT_TASK_ID), can_write=False)
    store: SqlAlchemyProposalStore
    async with proposal_stores(analysis_sessions, actor).open() as store:
        assert await store.get(record.view.proposal_id) == record
        with pytest.raises(PermissionDenied, match="architecture_write_denied"):
            await store.claim(proposal_record(proposal_chat), "2" * 64)
        with pytest.raises(PermissionDenied, match="architecture_write_denied"):
            await store.decision(record.view, uuid4(), "3" * 64, ProposalAction.CANCEL)


async def test_recovery_interrupts_attempt_and_late_result_cannot_revive_it(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)
    await claim(context, record, "1" * 64)
    store: SqlAlchemyProposalStore
    await recover_proposals(context)
    async with context.open() as store:
        assert not await store.finish(ready_record(record))
    async with context.open() as store:
        persisted: ProposalRecord = await store.get(record.view.proposal_id)
        assert persisted.view.status == "interrupted"
        assert persisted.command == record.command
        assert persisted.candidate_json is None
        assert persisted.response_json is None
        assert (await store.replay(record.command.operation_id, "1" * 64)) == ProposalReceipt(
            proposal_id=persisted.view.proposal_id,
            chat_id=persisted.view.chat_id,
            parent_proposal_id=None,
            status=ProposalStatus.INTERRUPTED,
        )


@pytest.mark.parametrize("expired_only", [False, True])
async def test_recovery_is_workspace_scoped_and_leaves_terminal_results_unchanged(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID, expired_only: bool
) -> None:
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)
    record: ProposalRecord = replace(
        proposal_record(proposal_chat), deadline=datetime.now(UTC) - timedelta(seconds=1)
    )
    ready: ProposalRecord = proposal_record(proposal_chat)
    await claim(context, record, "1" * 64)
    await claim(context, ready, "2" * 64)
    store: SqlAlchemyProposalStore
    async with context.open() as store:
        assert await store.finish(ready_record(ready))
    foreign_workspace: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        session.add(WorkspaceRow(id=foreign_workspace, title="Other recovery scope"))
    foreign: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = SqlAlchemyStoreContext(
        analysis_sessions,
        partial(
            SqlAlchemyProposalStore,
            actor=ActorContext.local(DEFAULT_TASK_ID),
            workspace_id=foreign_workspace,
        ),
    )

    await recover_proposals(foreign, expired_only=expired_only)

    async with context.open() as store:
        assert await store.get(record.view.proposal_id) == record
    await recover_proposals(context, expired_only=expired_only)
    async with context.open() as store:
        recovered: ProposalRecord = await store.get(record.view.proposal_id)
        assert recovered.view.status == ("failed" if expired_only else "interrupted")
        assert recovered.view.diagnostics == (
            "deadline_exceeded"
            if expired_only
            else "Выполнение прервано перезапуском. Запросите новый вариант.",
        )
    await recover_proposals(context, expired_only=not expired_only)
    async with context.open() as store:
        assert await store.get(record.view.proposal_id) == recovered
        assert await store.get(ready.view.proposal_id) == ready_record(ready)


async def test_expiry_skips_locked_cancellation_and_cannot_overwrite_its_commit(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)
    record: ProposalRecord = replace(
        proposal_record(proposal_chat), deadline=datetime.now(UTC) - timedelta(seconds=1)
    )
    await claim(context, record, "1" * 64)
    holder: SqlAlchemyProposalStore
    async with context.open() as holder:
        await holder.get(record.view.proposal_id, lock=True)
        async with asyncio.timeout(3):
            await recover_proposals(context, expired_only=True)
        await holder.decision(
            record.view.with_status(ProposalStatus.CANCELLED),
            uuid4(),
            "2" * 64,
            ProposalAction.CANCEL,
        )

    await recover_proposals(context, expired_only=True)
    await recover_proposals(context)

    store: SqlAlchemyProposalStore
    async with context.open() as store:
        assert not await store.finish(ready_record(record))
        saved: ProposalRecord = await store.get(record.view.proposal_id)
        assert saved.view.status == "cancelled"
        assert saved.view.diagnostics == ()
        assert saved.candidate_json is None
        assert saved.response_json is None


@pytest.mark.parametrize(
    "column", ["command_json", "base_json", "pins_json", "context_json", "profile_json"]
)
async def test_database_protects_each_immutable_proposal_input(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID, column: str
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    await claim(proposal_stores(analysis_sessions), record, "1" * 64)
    session: AsyncSession

    with pytest.raises(DBAPIError, match="immutable proposal input or result"):
        async with analysis_sessions() as session, session.begin():
            await session.execute(
                update(ProposalRow)
                .where(ProposalRow.id == record.view.proposal_id)
                .values({column: "tampered payload"}),
            )

    store: SqlAlchemyProposalStore
    async with proposal_stores(analysis_sessions).open() as store:
        assert await store.get(record.view.proposal_id) == record


@pytest.mark.parametrize("column", ["candidate_json", "response_json"])
async def test_database_protects_finished_proposal_result(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID, column: str
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)
    await claim(context, record, "1" * 64)
    ready: ProposalRecord = ready_record(record)
    store: SqlAlchemyProposalStore
    async with context.open() as store:
        assert await store.finish(ready)
    session: AsyncSession

    with pytest.raises(DBAPIError, match="immutable proposal input or result"):
        async with analysis_sessions() as session, session.begin():
            await session.execute(
                update(ProposalRow)
                .where(ProposalRow.id == record.view.proposal_id)
                .values({column: "tampered result"}),
            )

    async with context.open() as store:
        assert await store.get(record.view.proposal_id) == ready


async def test_database_protects_operation_receipt_from_rewrite_and_deletion(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    await claim(proposal_stores(analysis_sessions), record, "1" * 64)
    statement: str
    for statement in (
        "UPDATE architecture_proposal_commands SET payload_digest = 'tampered'",
        "DELETE FROM architecture_proposal_commands",
    ):
        session: AsyncSession
        with pytest.raises(DBAPIError, match="immutable"):
            async with analysis_sessions() as session, session.begin():
                await session.execute(text(statement))
    store: SqlAlchemyProposalStore
    async with proposal_stores(analysis_sessions).open() as store:
        assert await store.replay(record.command.operation_id, "1" * 64) == ProposalReceipt(
            proposal_id=record.view.proposal_id,
            chat_id=record.view.chat_id,
            parent_proposal_id=None,
            status=ProposalStatus.RUNNING,
        )


@pytest.mark.parametrize("field", ["rationale", "alternative", "diff", "review_digest"])
async def test_database_protects_reviewed_card_after_generation(
    analysis_sessions: async_sessionmaker[AsyncSession], proposal_chat: UUID, field: str
) -> None:
    record: ProposalRecord = proposal_record(proposal_chat)
    context: SqlAlchemyStoreContext[SqlAlchemyProposalStore] = proposal_stores(analysis_sessions)
    store: SqlAlchemyProposalStore
    ready: ProposalRecord = ready_record(record)
    async with context.open() as store:
        await store.claim(record, "1" * 64)
        assert await store.finish(ready)
    changes: dict[str, object] = {
        "rationale": "Substituted rationale after review",
        "alternative": "Substituted alternative after review",
        "diff": (ProposalDelta(path="/decisions/forged", before=None, after="Forged change"),),
        "review_digest": "9" * 64,
    }
    session: AsyncSession

    with pytest.raises(DBAPIError, match="immutable proposal input or result"):
        async with analysis_sessions() as session, session.begin():
            await session.execute(
                update(ProposalRow)
                .where(ProposalRow.id == record.view.proposal_id)
                .values(
                    view_json=ready.view.model_copy(
                        update={field: changes[field]}
                    ).model_dump_json()
                )
            )

    async with context.open() as store:
        assert await store.get(record.view.proposal_id) == ready
