import asyncio
import json
import os
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatSnapshot,
    ChatView,
    RunView,
)
from solution_architect_ai.application.models.outbound.chat_title_models import TitleConversation
from solution_architect_ai.di.database import database_url
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.chat_title_store import SqlAlchemyChatTitleStore
from solution_architect_ai.persistence.models import ChatRow, MessageRow, RunRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="client")
async def title_client() -> AsyncGenerator[httpx.AsyncClient]:
    assert bootstrap().llm.model == "fake-chat"
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


def fake_url() -> str:
    url: str = os.environ["SAA_LLM__BASE_URL"].removesuffix("/v1")
    assert url.startswith("http://127.0.0.1:")
    return url


async def snapshot(client: httpx.AsyncClient, chat: UUID) -> ChatSnapshot:
    response: httpx.Response = await client.get(f"/api/chats/{chat}")
    assert response.status_code == 200
    return ChatSnapshot.model_validate_json(response.content)


async def wait_for_title(client: httpx.AsyncClient, chat: UUID) -> ChatView:
    async with asyncio.timeout(15):
        while True:
            view: ChatView = (await snapshot(client, chat)).chat
            if view.title_state not in {"pending", "running"}:
                return view
            await asyncio.sleep(0.03)


async def wait_for_answer(client: httpx.AsyncClient, chat: UUID) -> None:
    async with asyncio.timeout(15):
        while True:
            view: ChatSnapshot = await snapshot(client, chat)
            if view.runs[-1].status == RunStatus.COMPLETED:
                return
            await asyncio.sleep(0.03)


async def start(client: httpx.AsyncClient, prompt: str) -> UUID:
    response: httpx.Response = await client.post("/api/chats", json={})
    assert response.status_code == 201
    chat: ChatView = ChatView.model_validate_json(response.content)
    assert chat.title == "Новый чат"
    response = await client.post(
        f"/api/chats/{chat.id}/runs", json={"command_id": str(uuid4()), "content": prompt}
    )
    assert response.status_code == 202
    return chat.id


async def matching_calls(token: str) -> list[object]:
    async with httpx.AsyncClient() as provider:
        response: httpx.Response = await provider.get(fake_url() + "/test/title/requests")
    assert response.status_code == 200
    # This is the fake provider's observed HTTP payload, not a recreation of title generation.
    records: object = response.json()
    assert isinstance(records, list)
    return [record for record in records if token in json.dumps(record, ensure_ascii=False)]


@pytest.mark.parametrize(
    ("marker", "expected"),
    [("", "Границы платёжного сервиса"), ("[title:english]", "Payment service boundaries")],
)
async def test_actual_model_call_produces_a_nontrivial_title_and_persists(
    client: httpx.AsyncClient, marker: str, expected: str
) -> None:
    token: str = uuid4().hex
    prompt: str = f"""Нужна помощь
Границы платёжных обязанностей. {token}"""
    if marker:
        prompt = f"Need help. Discuss payment responsibilities. {marker} {token}"
    chat: UUID = await start(client, prompt)
    view: ChatView = await wait_for_title(client, chat)
    assert view.title == expected
    assert view.last_question is not None
    assert view.last_question.text == prompt
    assert view.last_question.asked_at == (await snapshot(client, chat)).runs[0].created_at
    assert view.title_state == "completed"
    assert (await snapshot(client, chat)).runs[0].status == RunStatus.COMPLETED
    assert len(await matching_calls(token)) == 1
    assert (await snapshot(client, chat)).chat == view
    listed: httpx.Response = await client.get("/api/chats")
    assert [ChatView.model_validate(row) for row in listed.json()] == [view]


@pytest.mark.parametrize(
    "marker",
    ["[title:error]", "[title:empty]", "[title:markdown]", "[title:multiline]", "[title:long]"],
)
async def test_provider_or_validation_failure_keeps_the_neutral_name(
    client: httpx.AsyncClient, marker: str
) -> None:
    chat: UUID = await start(client, "Do not copy this sentence as a title. " + marker)
    view: ChatView = await wait_for_title(client, chat)
    assert view.title_state == "failed"
    assert view.title == "Новый чат"
    assert (await snapshot(client, chat)).runs[0].status == RunStatus.COMPLETED


@pytest.mark.parametrize("manual", ["План интеграции", "Новый чат"])
async def test_manual_rename_wins_over_a_blocked_model_and_parallel_replays(
    client: httpx.AsyncClient, manual: str
) -> None:
    token: str = uuid4().hex
    chat: UUID = await start(client, f"Нужна помощь для платёжного сервиса. [title:hold:{token}]")
    await wait_for_answer(client, chat)
    async with asyncio.timeout(5):
        while True:
            if await matching_calls(token):
                break
            await asyncio.sleep(0.02)
    assert (await snapshot(client, chat)).chat.title == "Новый чат"
    renamed: httpx.Response = await client.patch(f"/api/chats/{chat}", json={"title": manual})
    assert renamed.status_code == 200
    async with httpx.AsyncClient() as provider:
        await provider.post(fake_url() + f"/test/title/release/{token}")
    command: dict[str, str] = {
        "command_id": str(uuid4()),
        "content": "Continue discussing integration",
    }
    replies: tuple[httpx.Response, ...] = tuple(
        await asyncio.gather(
            *(client.post(f"/api/chats/{chat}/runs", json=command) for _ in range(3))
        )
    )
    assert all(reply.status_code == 202 for reply in replies)
    assert len({RunView.model_validate_json(reply.content).id for reply in replies}) == 1
    # The shared capacity admits this answer only after the blocked title use case finishes.
    await wait_for_answer(client, chat)
    assert (await snapshot(client, chat)).chat.title == manual
    assert (await snapshot(client, chat)).chat.title_state == "manual"
    assert len(await matching_calls(token)) == 1


async def test_parallel_dispatchers_claim_one_durable_title_attempt() -> None:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    chat_id: UUID = uuid4()
    try:
        session: AsyncSession
        async with AsyncSession(engine) as session, session.begin():
            chat: ChatRow = ChatRow(
                id=chat_id,
                task_id=DEFAULT_TASK_ID,
                title="Новый чат",
                title_generation_status=RunStatus.QUEUED,
            )
            user: MessageRow = MessageRow(
                chat_id=chat_id, role="user", content="Payments boundary", position=1
            )
            answer: MessageRow = MessageRow(
                chat_id=chat_id, role="assistant", content="Separate settlement", position=2
            )
            session.add_all([chat, user, answer])
            await session.flush()
            session.add(
                RunRow(
                    chat_id=chat_id,
                    command_id=uuid4(),
                    payload_digest="synthetic",
                    assistant_message_id=answer.id,
                    model="fake-chat",
                    config_digest="synthetic",
                    status="completed",
                    incomplete=False,
                )
            )

        async def claim() -> TitleConversation | None:
            async with AsyncSession(engine) as session, session.begin():
                return await SqlAlchemyChatTitleStore(session).claim_title()

        claimed: list[TitleConversation | None] = list(
            await asyncio.gather(*(claim() for _ in range(8)))
        )
        assert [item for item in claimed if item is not None] == [
            TitleConversation(chat_id, "Payments boundary", "Separate settlement")
        ]
    finally:
        await engine.dispose()


async def test_expired_title_attempt_rejects_reclaim_and_late_result() -> None:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    chat_id: UUID = uuid4()
    try:
        session: AsyncSession
        async with AsyncSession(engine) as session, session.begin():
            session.add(
                ChatRow(
                    id=chat_id,
                    task_id=DEFAULT_TASK_ID,
                    title="Новый чат",
                    title_generation_status=RunStatus.RUNNING,
                    title_claimed_at=datetime.now(UTC) - timedelta(seconds=31),
                    title_revision=4,
                )
            )

        async with AsyncSession(engine) as session, session.begin():
            assert await SqlAlchemyChatTitleStore(session).claim_title() is None
        async with AsyncSession(engine) as session, session.begin():
            await SqlAlchemyChatTitleStore(session).finish_title(chat_id, "Late model result")

        async with AsyncSession(engine) as session:
            row: ChatRow | None = await session.get(ChatRow, chat_id)
            assert row is not None
            assert row.title_generation_status == RunStatus.FAILED
            assert row.title == "Новый чат"
            assert row.title_claimed_at is None
            assert row.title_revision == 5
    finally:
        await engine.dispose()
