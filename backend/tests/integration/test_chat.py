import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatSnapshot,
    ChatUpdate,
    ChatView,
    DiscussionStateView,
    Preferences,
    RunView,
)
from solution_architect_ai.application.models.inbound.discussion_models import DiscussionView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.models import ChatRow, TaskRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.persistence.store import SqlAlchemyStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="client")
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    assert os.environ.get("SAA_DATABASE__DATABASE", "").endswith("_test"), (
        "Use a dedicated _test database"
    )
    app: FastAPI = create_app()
    http: httpx.AsyncClient
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        yield http


async def new_chat(client: httpx.AsyncClient) -> UUID:
    result: httpx.Response = await client.post("/api/chats", json={"title": "Новый диалог"})
    assert result.status_code == 201
    return ChatView.model_validate_json(result.content, strict=True).id


async def chat_history(client: httpx.AsyncClient, chat_id: UUID) -> ChatSnapshot:
    response: httpx.Response = await client.get(f"/api/chats/{chat_id}")
    return ChatSnapshot.model_validate_json(response.content, strict=True)


async def wait_terminal(
    client: httpx.AsyncClient, run_id: UUID, *, wait_seconds: float = 15
) -> RunView:
    async with asyncio.timeout(wait_seconds):
        while True:
            response: httpx.Response = await client.get(f"/api/runs/{run_id}")
            assert response.status_code == 200
            run: RunView = RunView.model_validate_json(response.content, strict=True)
            if run.status.terminal:
                return run
            await asyncio.sleep(0.03)


async def test_two_chats_persist_independent_history_and_replay_start(
    client: httpx.AsyncClient,
) -> None:
    first: UUID = await new_chat(client)
    second: UUID = await new_chat(client)
    body: dict[str, str] = {"command_id": str(uuid4()), "content": "Привет"}
    started: httpx.Response = await client.post(f"/api/chats/{first}/runs", json=body)
    assert started.status_code == 202
    run_id: UUID = RunView.model_validate_json(started.content, strict=True).id
    repeated: httpx.Response = await client.post(f"/api/chats/{first}/runs", json=body)
    assert RunView.model_validate_json(repeated.content, strict=True).id == run_id
    result: RunView = await wait_terminal(client, run_id)
    assert result.status == RunStatus.COMPLETED
    assert result.incomplete is False
    assert result.source_check is False
    assert result.content
    assert len(result.config_digest) == 64
    first_history: ChatSnapshot = await chat_history(client, first)
    second_history: ChatSnapshot = await chat_history(client, second)
    assert len(first_history.messages) == 2
    assert not second_history.messages
    conflict: httpx.Response = await client.post(
        f"/api/chats/{first}/runs", json={**body, "content": "Другая команда"}
    )
    assert conflict.status_code == 409


async def test_unknown_lookup_persists_a_scoped_source_check_instead_of_a_model_claim(
    client: httpx.AsyncClient,
) -> None:
    chat: UUID = await new_chat(client)
    command: dict[str, str] = {
        "command_id": str(uuid4()),
        "content": "Что требует R-99? Приведи цитату и ссылку.",
    }
    started: httpx.Response = await client.post(f"/api/chats/{chat}/runs", json=command)
    run_id: UUID = RunView.model_validate_json(started.content, strict=True).id
    result: RunView = await wait_terminal(client, run_id)
    assert result.status == RunStatus.COMPLETED
    assert "R-99" in result.content
    assert "не подтвержд" in result.content
    assert "](/requirements)" in result.content
    assert "requirement=" not in result.content
    assert result.source_check is True
    history: ChatSnapshot = await chat_history(client, chat)
    assert len(history.messages) == 2
    assert history.messages[-1].content == result.content
    assert history.runs[-1].source_check is True
    assert history.runs[-1].model == result.model


async def create_source_discussion(
    client: httpx.AsyncClient,
) -> tuple[ChatView, DiscussionView]:
    uploaded: httpx.Response = await client.post(
        f"/api/documents?operation_id={uuid4()}&filename=BRD.md",
        content=b"# BRD\n\nR-02 Load the reference data daily.\n",
        headers={"Content-Type": "text/markdown"},
    )
    assert uploaded.status_code == 201
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    parsed: ParsedDocument = TypeAdapter(ParsedDocument).validate_json(
        (await client.get(f"/api/document-versions/{version.version_id}/parsed")).content
    )
    created: httpx.Response = await client.post(
        "/api/discussions",
        json={
            "operation_id": str(uuid4()),
            "subject": {
                "kind": "source",
                "version_id": str(version.version_id),
                "fragment_id": str(parsed.fragments[-1].fragment_id),
            },
        },
    )
    assert created.status_code == 201
    chat: ChatView = ChatView.model_validate_json(created.content)
    assert (chat.state, chat.state_revision) == ("open", 0)
    assert chat.discussion_kind == "source"
    updated: httpx.Response = await client.patch(
        f"/api/chats/{chat.id}", json={"title": "R-02@BRD v1", "pinned": True}
    )
    assert ChatView.model_validate_json(updated.content).discussion_kind == "source"
    source: DiscussionView = DiscussionView.model_validate_json(
        (await client.get(f"/api/chats/{chat.id}/discussion")).content
    )
    return chat, source


async def test_finish_history_reopen_and_resume_preserve_messages_model_and_source(
    client: httpx.AsyncClient,
) -> None:
    chat: ChatView
    source: DiscussionView
    chat, source = await create_source_discussion(client)
    prompt: dict[str, str] = {"command_id": str(uuid4()), "content": "How should R-02 be loaded?"}
    run: RunView = RunView.model_validate_json(
        (await client.post(f"/api/chats/{chat.id}/runs", json=prompt)).content
    )
    await wait_terminal(client, run.id)
    before: ChatSnapshot = await chat_history(client, chat.id)
    close: dict[str, str | int] = {
        "operation_id": str(uuid4()),
        "state": "closed",
        "expected_revision": 0,
    }
    response: httpx.Response = await client.post(f"/api/chats/{chat.id}/state", json=close)
    assert response.status_code == 200
    assert DiscussionStateView.model_validate_json(response.content).state_revision == 1
    assert (
        await client.post(f"/api/chats/{chat.id}/state", json=close)
    ).content == response.content
    closed: ChatSnapshot = await chat_history(client, chat.id)
    assert (closed.chat.id, closed.chat.state, closed.chat.title, closed.chat.pinned) == (
        chat.id,
        "closed",
        "R-02@BRD v1",
        True,
    )
    assert closed.chat.discussion_kind == "source"
    assert closed.messages == before.messages
    assert closed.runs == before.runs
    assert closed.runs[0].model == "fake-chat"
    assert [
        ChatView.model_validate(item)
        for item in (await client.get("/api/chats")).json()
        if item["id"] == str(chat.id)
    ] == [closed.chat]
    assert (await client.get(f"/api/chats/{chat.id}/discussion")).json() == source.model_dump(
        mode="json"
    )
    blocked: httpx.Response = await client.post(
        f"/api/chats/{chat.id}/runs",
        json={"command_id": str(uuid4()), "content": "Blocked"},
    )
    assert (blocked.status_code, blocked.json()["code"]) == (409, "discussion_closed")
    # Replaying an accepted send after closure still returns the existing run.
    assert (
        RunView.model_validate_json(
            (await client.post(f"/api/chats/{chat.id}/runs", json=prompt)).content
        ).id
        == run.id
    )
    resumed: httpx.Response = await client.post(
        f"/api/chats/{chat.id}/state",
        json={
            "operation_id": str(uuid4()),
            "state": "open",
            "expected_revision": 1,
        },
    )
    assert resumed.status_code == 200
    assert DiscussionStateView.model_validate_json(resumed.content).state_revision == 2
    stale: httpx.Response = await client.post(
        f"/api/chats/{chat.id}/state", json={**close, "operation_id": str(uuid4())}
    )
    assert (stale.status_code, stale.json()["code"]) == (409, "discussion_revision_changed")
    # A delayed retry cannot close the resumed topic again.
    assert (
        await client.post(f"/api/chats/{chat.id}/state", json=close)
    ).content == response.content
    reopened: ChatSnapshot = await chat_history(client, chat.id)
    assert (reopened.chat.state, reopened.chat.state_revision) == ("open", 2)
    assert reopened.messages == before.messages
    continued: httpx.Response = await client.post(
        f"/api/chats/{chat.id}/runs",
        json={"command_id": str(uuid4()), "content": "Continue R-02"},
    )
    assert continued.status_code == 202
    await wait_terminal(client, RunView.model_validate_json(continued.content).id)
    after: ChatSnapshot = await chat_history(client, chat.id)
    assert after.messages[:2] == before.messages
    assert len(after.messages) == 4
    assert (await client.get(f"/api/chats/{chat.id}/discussion")).json() == source.model_dump(
        mode="json"
    )


async def test_state_command_rejects_changed_payload_cross_chat_and_parallel_stale_writes(
    client: httpx.AsyncClient,
) -> None:
    chat: UUID = await new_chat(client)
    other: UUID = await new_chat(client)
    command: dict[str, str | int] = {
        "operation_id": str(uuid4()),
        "state": "closed",
        "expected_revision": 0,
    }
    assert (await client.post(f"/api/chats/{chat}/state", json=command)).status_code == 200
    changed: httpx.Response = await client.post(
        f"/api/chats/{chat}/state", json={**command, "state": "open"}
    )
    assert (changed.status_code, changed.json()["code"]) == (409, "operation_payload_changed")
    foreign: httpx.Response = await client.post(f"/api/chats/{other}/state", json=command)
    assert (foreign.status_code, foreign.json()["code"]) == (409, "operation_scope_mismatch")
    concurrent: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        client.post(f"/api/chats/{other}/state", json={**command, "operation_id": str(uuid4())}),
        client.post(f"/api/chats/{other}/state", json={**command, "operation_id": str(uuid4())}),
    )
    assert sorted(item.status_code for item in concurrent) == [200, 409]


@pytest.mark.parametrize("prompt", ["[error]", "[empty]", "[truncated]", "[disconnect]"])
async def test_llm_failure_never_becomes_a_complete_answer(
    client: httpx.AsyncClient, prompt: str
) -> None:
    chat: UUID = await new_chat(client)
    started: httpx.Response = await client.post(
        f"/api/chats/{chat}/runs", json={"command_id": str(uuid4()), "content": prompt}
    )
    run_id: UUID = RunView.model_validate_json(started.content, strict=True).id
    result: RunView = await wait_terminal(client, run_id)
    assert result.status == RunStatus.FAILED
    assert result.incomplete is True
    assert result.error_code


async def test_server_cancel_is_idempotent_and_preserves_partial_output(
    client: httpx.AsyncClient,
) -> None:
    chat: UUID = await new_chat(client)
    started: httpx.Response = await client.post(
        f"/api/chats/{chat}/runs", json={"command_id": str(uuid4()), "content": "[slow]"}
    )
    run_id: UUID = RunView.model_validate_json(started.content, strict=True).id
    closing: httpx.Response = await client.post(
        f"/api/chats/{chat}/state",
        json={
            "operation_id": str(uuid4()),
            "state": "closed",
            "expected_revision": 0,
        },
    )
    assert (closing.status_code, closing.json()["code"]) == (409, "discussion_run_active")
    assert (await client.post(f"/api/runs/{run_id}/cancel")).status_code == 200
    result: RunView = await wait_terminal(client, run_id)
    assert result.status == RunStatus.CANCELLED
    assert result.incomplete is True
    repeated: httpx.Response = await client.post(f"/api/runs/{run_id}/cancel")
    assert RunView.model_validate_json(repeated.content, strict=True).status == RunStatus.CANCELLED


async def test_theme_is_stored_in_postgres(client: httpx.AsyncClient) -> None:
    response: httpx.Response = await client.put("/api/preferences", json={"theme": "dark"})
    assert response.status_code == 200
    saved: httpx.Response = await client.get("/api/preferences")
    assert Preferences.model_validate_json(saved.content, strict=True).theme == "dark"
    await client.put("/api/preferences", json={"theme": "system"})


async def test_model_availability_is_separate_from_history(client: httpx.AsyncClient) -> None:
    response: httpx.Response = await client.get("/api/model")
    assert response.status_code == 200
    payload: object = response.json()
    assert payload == {"model": "fake-chat", "available": True}
    assert (await client.get("/api/chats")).status_code == 200


async def test_parallel_replay_creates_one_run(client: httpx.AsyncClient) -> None:
    chat: UUID = await new_chat(client)
    command: dict[str, str] = {"command_id": str(uuid4()), "content": "Конкурентный повтор"}
    first: httpx.Response
    second: httpx.Response
    first, second = await asyncio.gather(
        client.post(f"/api/chats/{chat}/runs", json=command),
        client.post(f"/api/chats/{chat}/runs", json=command),
    )
    assert first.status_code == second.status_code == 202
    first_run: UUID = RunView.model_validate_json(first.content, strict=True).id
    assert first_run == RunView.model_validate_json(second.content, strict=True).id
    await wait_terminal(client, first_run)
    snapshot: ChatSnapshot = await chat_history(client, chat)
    assert len(snapshot.runs) == 1
    assert len(snapshot.messages) == 2


async def test_shutdown_and_restart_preserve_partial_history_without_replaying() -> None:
    assert os.environ.get("SAA_DATABASE__DATABASE", "").endswith("_test")
    app: FastAPI = create_app()
    http: httpx.AsyncClient
    command: dict[str, str] = {"command_id": str(uuid4()), "content": "[slow] restart"}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        chat: UUID = await new_chat(http)
        started: httpx.Response = await http.post(f"/api/chats/{chat}/runs", json=command)
        run_id: UUID = RunView.model_validate_json(started.content, strict=True).id
        async with asyncio.timeout(5):
            while True:
                response: httpx.Response = await http.get(f"/api/runs/{run_id}")
                current: RunView = RunView.model_validate_json(response.content, strict=True)
                if current.content:
                    break
                await asyncio.sleep(0.02)
    restarted: FastAPI = create_app()
    async with (
        restarted.router.lifespan_context(restarted),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restarted), base_url="http://test"
        ) as http,
    ):
        restored: httpx.Response = await http.get(f"/api/runs/{run_id}")
        run: RunView = RunView.model_validate_json(restored.content, strict=True)
        assert run.status == RunStatus.FAILED
        assert run.incomplete is True
        assert run.content
        replay: httpx.Response = await http.post(f"/api/chats/{chat}/runs", json=command)
        assert RunView.model_validate_json(replay.content, strict=True).id == run_id
        assert len((await chat_history(http, chat)).messages) == 2


async def test_manual_title_survives_late_answer_and_replay(client: httpx.AsyncClient) -> None:
    created: httpx.Response = await client.post("/api/chats", json={})
    chat: UUID = ChatView.model_validate_json(created.content).id
    token: UUID = uuid4()
    command: dict[str, str] = {
        "command_id": str(uuid4()),
        "content": f"# **Платежи** [answer:hold:{token}]",
    }
    response: httpx.Response = await client.post(f"/api/chats/{chat}/runs", json=command)
    run: UUID = RunView.model_validate_json(response.content).id
    async with asyncio.timeout(15):
        while True:
            snapshot: ChatSnapshot = await chat_history(client, chat)
            if snapshot.runs[0].content:
                break
            await asyncio.sleep(0.03)
    fake_url: str = os.environ["SAA_LLM__BASE_URL"].removesuffix("/v1")
    assert fake_url.startswith("http://127.0.0.1:")
    try:
        assert snapshot.chat.title == "Новый чат"
        renamed: httpx.Response = await client.patch(
            f"/api/chats/{chat}", json={"title": "  Мой план  "}
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Мой план"
        assert (await chat_history(client, chat)).runs[0].status == RunStatus.RUNNING
    finally:
        async with httpx.AsyncClient() as provider:
            release: httpx.Response = await provider.post(f"{fake_url}/test/answer/release/{token}")
            release.raise_for_status()
    assert (await wait_terminal(client, run)).status == RunStatus.COMPLETED
    replay: httpx.Response = await client.post(f"/api/chats/{chat}/runs", json=command)
    assert RunView.model_validate_json(replay.content, strict=True).id == run
    assert (await chat_history(client, chat)).chat.title == "Мой план"


async def test_manual_name_before_first_message_is_preserved(
    client: httpx.AsyncClient,
) -> None:
    created: httpx.Response = await client.post("/api/chats", json={})
    chat: UUID = ChatView.model_validate_json(created.content).id
    await client.patch(f"/api/chats/{chat}", json={"title": "Новый чат"})
    started: httpx.Response = await client.post(
        f"/api/chats/{chat}/runs", json={"command_id": str(uuid4()), "content": "Другой заголовок"}
    )
    await wait_terminal(client, RunView.model_validate_json(started.content).id)
    assert (await chat_history(client, chat)).chat.title == "Новый чат"


async def test_pin_and_unpin_preserve_other_chat(
    client: httpx.AsyncClient,
) -> None:
    first: UUID = await new_chat(client)
    second: UUID = await new_chat(client)
    response: httpx.Response = await client.patch(f"/api/chats/{first}", json={"pinned": True})
    assert response.status_code == 200
    assert (await chat_history(client, first)).chat.pinned is True
    assert (await chat_history(client, second)).chat.pinned is False
    listed: list[ChatView] = [
        ChatView.model_validate(row) for row in (await client.get("/api/chats")).json()
    ]
    assert [row.id for row in listed] == [first, second]
    await client.patch(f"/api/chats/{first}", json={"pinned": False})
    missing_url: str = f"/api/chats/{uuid4()}"
    assert (await client.get(missing_url)).status_code == 404
    assert (await client.patch(missing_url, json={"pinned": True})).status_code == 404
    listed = [ChatView.model_validate(row) for row in (await client.get("/api/chats")).json()]
    assert [row.id for row in listed] == [second, first]
    assert all(not row.pinned for row in listed)


async def test_pinned_list_and_updates_are_isolated_by_task(
    client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    local: UUID = await new_chat(client)
    task_id: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions.begin() as session:
        original: TaskRow | None = await session.get(TaskRow, DEFAULT_TASK_ID)
        assert original is not None
        session.add(
            TaskRow(
                id=task_id,
                project_id=original.project_id,
                repository_id=original.repository_id,
                title="Other task",
            )
        )
        await session.flush()
        store: SqlAlchemyStore = SqlAlchemyStore(session, task_id=task_id)
        foreign: ChatView = await store.create_chat("Foreign chat")
        await store.update_chat(foreign.id, ChatUpdate(pinned=True))
        # Neither insertion order nor UUID order alone gives newest first.
        identifier: int
        day: int
        for identifier, day in ((1, 1), (3, 2), (2, 2)):
            session.add(
                ChatRow(
                    id=UUID(int=identifier),
                    task_id=DEFAULT_TASK_ID,
                    title=f"Archived {identifier}",
                    created_at=datetime(2025, 1, day, tzinfo=UTC),
                )
            )
    listed: list[ChatView] = [
        ChatView.model_validate(row) for row in (await client.get("/api/chats")).json()
    ]
    assert [row.id for row in listed] == [local, UUID(int=2), UUID(int=3), UUID(int=1)]
    assert (
        await client.patch(f"/api/chats/{foreign.id}", json={"pinned": False})
    ).status_code == 404
    async with analysis_sessions() as session:
        foreign_list: list[ChatView] = await SqlAlchemyStore(
            session, task_id=task_id
        ).queries.list_chats()
        assert [(row.id, row.title, row.pinned) for row in foreign_list] == [
            (foreign.id, "Foreign chat", True)
        ]
