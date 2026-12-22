import asyncio
import os
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from typing import Final
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.worker_http import (
    create_chat,
    independent_analysis,
    start_chat,
    terminal_run,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView, MessageView, RunView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.outbound.chat_models import Chunk
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunErrorCode, RunStatus
from solution_architect_ai.infrastructure.llm.chat import LangChainLLM
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.persistence.discussions.models import DiscussionRow
from solution_architect_ai.persistence.extractions.extraction_store import SqlAlchemyExtractionStore
from solution_architect_ai.persistence.store import SqlAlchemyStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="queue_app")
async def queue_app_fixture() -> AsyncIterator[FastAPI]:
    assert os.environ.get("SAA_DATABASE__DATABASE", "").endswith("_test")
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):
        yield app


async def test_corrupt_discussion_job_is_terminal_without_stopping_neighbors(
    queue_app: FastAPI,
) -> None:
    sessions: async_sessionmaker[AsyncSession] = await queue_app.state.dishka_container.get(
        async_sessionmaker[AsyncSession]
    )
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=queue_app), base_url="http://test"
    ) as client:
        broken_chat: UUID = await create_chat(client)
        session: AsyncSession
        async with sessions.begin() as session:
            session.add(DiscussionRow(chat_id=broken_chat, binding_json="{"))
        broken: RunView = await start_chat(client, broken_chat)
        failed: RunView = await terminal_run(client, broken.id)
        assert failed.status == RunStatus.FAILED
        assert failed.error_code is not None
        assert failed.error_code == "stored_data_corrupt"
        assert failed.incomplete is True
        # A broken binding must not make the rest of the chat list unreadable.
        listing: httpx.Response = await client.get("/api/chats")
        assert listing.status_code == 200
        chats: list[ChatView] = TypeAdapter(list[ChatView]).validate_json(listing.content)
        assert next(chat for chat in chats if chat.id == broken_chat).discussion_kind is None
        neighbor: RunView = await start_chat(client, await create_chat(client))
        assert (await terminal_run(client, neighbor.id)).status == RunStatus.COMPLETED
        assert (await client.get("/api/health/ready")).status_code == 200
        await independent_analysis(client)


@pytest.mark.parametrize("sqlstate", ["40P01", "40001"])
async def test_one_claim_transaction_conflict_rolls_back_and_queue_keeps_working(
    queue_app: FastAPI, monkeypatch: pytest.MonkeyPatch, sqlstate: str
) -> None:
    original_set_status: Callable[
        [SqlAlchemyStore, UUID, RunStatus, RunErrorCode | None], Awaitable[RunView]
    ] = SqlAlchemyStore.set_status
    injected: bool = False

    async def conflicting_claim(
        store: SqlAlchemyStore,
        run_id: UUID,
        target: RunStatus,
        error: RunErrorCode | None = None,
    ) -> RunView:
        nonlocal injected
        result: RunView = await original_set_status(store, run_id, target, error)
        if target == RunStatus.RUNNING and not injected:
            injected = True
            await store.session.execute(
                text(
                    "DO $$ BEGIN RAISE EXCEPTION 'controlled conflict' USING ERRCODE = '"
                    + sqlstate
                    + "'; END $$"
                )
            )
        return result

    monkeypatch.setattr(SqlAlchemyStore, "set_status", conflicting_claim)
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=queue_app), base_url="http://test"
    ) as client:
        first: RunView = await start_chat(client, await create_chat(client))
        assert (await terminal_run(client, first.id)).status == RunStatus.COMPLETED
        assert injected
        second: RunView = await start_chat(client, await create_chat(client))
        assert (await terminal_run(client, second.id)).status == RunStatus.COMPLETED
        assert (await client.get("/api/health/ready")).status_code == 200
        await independent_analysis(client)


async def test_readiness_rejects_a_lost_required_worker(queue_app: FastAPI) -> None:
    task: asyncio.Task[None] = asyncio.create_task(asyncio.sleep(0))
    await task
    queue_app.state.worker_tasks = [task]
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=queue_app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.get("/api/health/ready")
        assert response.status_code == 503
        assert response.json() == {"code": "required_worker_unavailable"}


async def test_chat_and_extraction_wait_for_the_same_generation_slot(queue_app: FastAPI) -> None:
    chat_worker: RunWorker = await queue_app.state.dishka_container.get(RunWorker)
    extraction_worker: ExtractionWorker = await queue_app.state.dishka_container.get(
        ExtractionWorker
    )
    assert chat_worker.capacity is extraction_worker.capacity
    assert chat_worker.workflow.capacity is extraction_worker.workflow.capacity
    assert chat_worker.capacity.concurrency == 1
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=queue_app), base_url="http://test"
    ) as client:
        async with asyncio.timeout(30), asyncio.TaskGroup() as group:
            async with chat_worker.capacity.hold():
                chat: RunView = await start_chat(client, await create_chat(client), "Shared slot")
                analysis: asyncio.Task[ExtractionView] = group.create_task(
                    independent_analysis(client)
                )
                listed: list[ExtractionView] = []
                while not listed or listed[0].status != RunStatus.RUNNING:
                    response: httpx.Response = await client.get("/api/extractions")
                    assert response.status_code == 200
                    listed = TypeAdapter(list[ExtractionView]).validate_json(response.content)
                    await asyncio.sleep(0.01)
                assert len(listed) == 1
                waiting_extraction: ExtractionView = listed[0]
                chat_response: httpx.Response = await client.get(f"/api/runs/{chat.id}")
                waiting_chat: RunView = RunView.model_validate_json(chat_response.content)
                assert waiting_chat.status == RunStatus.QUEUED
                assert waiting_chat.content == ""
                assert waiting_extraction.requests == 0
                assert not waiting_extraction.requirements
            assert (await terminal_run(client, chat.id)).status == RunStatus.COMPLETED
        assert analysis.result().status == RunStatus.COMPLETED
        assert (await client.get("/api/health/ready")).status_code == 200


@pytest.mark.parametrize("sqlstate", ["40P01", "40001"])
async def test_analysis_claim_conflict_keeps_analysis_and_chat_workers_alive(
    queue_app: FastAPI, monkeypatch: pytest.MonkeyPatch, sqlstate: str
) -> None:
    original: Callable[
        [SqlAlchemyExtractionStore, UUID, RunStatus, str | None], Awaitable[ExtractionView]
    ] = SqlAlchemyExtractionStore.set_status
    # Keep the real chat in flight until PostgreSQL has rejected the analysis claim.
    streaming: asyncio.Event = asyncio.Event()
    conflicted: asyncio.Event = asyncio.Event()
    original_chunks: Callable[[LangChainLLM, list[MessageView]], AsyncGenerator[Chunk]] = (
        LangChainLLM.chunks
    )

    async def synchronized_chunks(
        model: LangChainLLM, messages: list[MessageView]
    ) -> AsyncGenerator[Chunk]:
        async with aclosing(original_chunks(model, messages)) as chunks:
            yield await anext(chunks)
            streaming.set()
            async with asyncio.timeout(15):
                await conflicted.wait()
            chunk: Chunk
            async for chunk in chunks:
                yield chunk

    monkeypatch.setattr(LangChainLLM, "chunks", synchronized_chunks)

    async def conflicting_claim(
        store: SqlAlchemyExtractionStore,
        run_id: UUID,
        target: RunStatus,
        error: str | None = None,
    ) -> ExtractionView:
        result: ExtractionView = await original(store, run_id, target, error)
        if target == RunStatus.RUNNING and not conflicted.is_set():
            try:
                await store.session.execute(
                    text(
                        "DO $$ BEGIN RAISE EXCEPTION 'controlled conflict' USING ERRCODE = '"
                        + sqlstate
                        + "'; END $$"
                    )
                )
            except DBAPIError:
                conflicted.set()
                raise
        return result

    monkeypatch.setattr(SqlAlchemyExtractionStore, "set_status", conflicting_claim)
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=queue_app), base_url="http://test"
    ) as client:
        neighbor: RunView = await start_chat(client, await create_chat(client), "Neighbor")
        async with asyncio.timeout(15):
            await streaming.wait()
        first_analysis: ExtractionView = await independent_analysis(client)
        assert conflicted.is_set()
        assert first_analysis.status == RunStatus.COMPLETED
        assert (await terminal_run(client, neighbor.id)).status == RunStatus.COMPLETED
        next_analysis: ExtractionView = await independent_analysis(client)
        assert next_analysis.status == RunStatus.COMPLETED
        assert first_analysis.requests == next_analysis.requests > 0
        assert (await client.get("/api/health/ready")).status_code == 200
