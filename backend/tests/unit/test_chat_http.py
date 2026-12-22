from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Final
from unittest.mock import Mock
from uuid import UUID

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from fastapi import FastAPI

from solution_architect_ai.application.errors.chat_errors import (
    ChatError,
    Conflict,
    Missing,
    StorageUnavailable,
    StoredDataCorrupt,
)
from solution_architect_ai.application.errors.clarification_errors import (
    ClarificationConflict,
    PermissionDenied,
)
from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatCreate,
    ChatSnapshot,
    ChatView,
    ModelStatus,
    Preferences,
    RunView,
)
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunStatus

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]
CHAT_ID: Final[UUID] = UUID(int=1)
TASK_ID: Final[UUID] = UUID(int=2)
CHAT: Final[ChatView] = ChatView(
    id=CHAT_ID,
    task_id=TASK_ID,
    title="Диалог",
    created_at=datetime(2026, 11, 30, tzinfo=UTC),
)
CHAT_JSON: Final[dict[str, object]] = {
    "id": str(CHAT_ID),
    "task_id": str(TASK_ID),
    "title": "Диалог",
    "pinned": False,
    "discussion_kind": None,
    "title_state": "manual",
    "title_revision": 0,
    "state": "open",
    "state_revision": 0,
    "created_at": "2026-11-30T00:00:00Z",
}


class ChatProvider(Provider):
    def __init__(self, service: ChatService) -> None:
        super().__init__()
        self.service: ChatService = service

    @provide(scope=Scope.APP)
    def chat(self) -> ChatService:
        return self.service


@pytest.fixture(name="chat_http")
async def chat_http_fixture() -> AsyncIterator[tuple[httpx.AsyncClient, Mock]]:
    service: Mock = Mock(spec=ChatService)
    service.model_status.return_value = ModelStatus(model="local-test", available=True)
    service.list_chats.return_value = [CHAT]
    service.create_chat.return_value = CHAT
    service.snapshot.return_value = ChatSnapshot(chat=CHAT, messages=[], runs=[])
    service.preferences.return_value = Preferences(theme="dark")
    service.save_preferences.return_value = Preferences(theme="light")
    app: FastAPI = create_app()
    original: AsyncContainer = app.state.dishka_container
    container: AsyncContainer = make_async_container(ChatProvider(service))
    app.state.dishka_container = container
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            yield client, service
    finally:
        await container.close()
        await original.close()


async def test_chat_http_uses_public_service_without_outbound_dependencies(
    chat_http: tuple[httpx.AsyncClient, Mock],
) -> None:
    client: httpx.AsyncClient
    service: Mock
    client, service = chat_http

    model: httpx.Response = await client.get("/api/model")
    chats: httpx.Response = await client.get("/api/chats")
    created: httpx.Response = await client.post("/api/chats", json={"title": "  Диалог  "})
    snapshot: httpx.Response = await client.get(f"/api/chats/{CHAT_ID}")
    preferences: httpx.Response = await client.get("/api/preferences")
    saved: httpx.Response = await client.put("/api/preferences", json={"theme": "light"})

    assert model.status_code == 200
    assert model.json() == {"model": "local-test", "available": True}
    assert chats.status_code == 200
    assert chats.json() == [CHAT_JSON]
    assert created.status_code == 201
    assert created.json() == CHAT_JSON
    assert snapshot.status_code == 200
    assert snapshot.json() == {"chat": CHAT_JSON, "messages": [], "runs": []}
    assert preferences.status_code == 200
    assert preferences.json() == {"theme": "dark"}
    assert saved.status_code == 200
    assert saved.json() == {"theme": "light"}
    for response in (model, chats, created, snapshot, preferences, saved):
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" not in response.headers
        assert "content-disposition" not in response.headers
    service.model_status.assert_awaited_once_with()
    service.list_chats.assert_awaited_once_with()
    service.create_chat.assert_awaited_once_with(ChatCreate(title="Диалог"))
    service.snapshot.assert_awaited_once_with(CHAT_ID)
    service.preferences.assert_awaited_once_with()
    service.save_preferences.assert_awaited_once_with(Preferences(theme="light"))


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (Missing("chat"), 404, "not_found"),
        (Conflict("active_run"), 409, "conflict"),
        (StorageUnavailable("offline"), 503, "database_unavailable"),
        (StoredDataCorrupt("invalid"), 500, "stored_data_corrupt"),
        (PermissionDenied("read"), 403, "permission_denied"),
        (ClarificationConflict("stale_question"), 409, "stale_question"),
    ],
)
async def test_registered_chat_errors_preserve_http_contract(
    chat_http: tuple[httpx.AsyncClient, Mock], error: ChatError, status: int, code: str
) -> None:
    client: httpx.AsyncClient
    service: Mock
    client, service = chat_http
    service.snapshot.side_effect = error

    response: httpx.Response = await client.get(f"/api/chats/{CHAT_ID}")

    assert response.status_code == status
    assert response.json() == {"code": code}
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_sse_preserves_event_wire_format_and_disables_storage_and_proxy_buffering(
    chat_http: tuple[httpx.AsyncClient, Mock],
) -> None:
    client: httpx.AsyncClient
    service: Mock
    client, service = chat_http
    run: RunView = RunView(
        id=UUID(int=3),
        chat_id=CHAT_ID,
        assistant_message_id=UUID(int=4),
        status=RunStatus.CANCELLED,
        sequence=7,
        content="Partial content",
        incomplete=True,
        error_code=None,
        model="local-test",
        config_digest="a" * 64,
        created_at=CHAT.created_at,
    )
    service.run.return_value = run

    response: httpx.Response = await client.get(f"/api/runs/{run.id}/events")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-accel-buffering"] == "no"
    assert "content-disposition" not in response.headers
    assert "content-security-policy" not in response.headers
    assert response.text == (
        f'id: 7\ndata: {{"run_id":"{run.id}","sequence":7,"kind":"snapshot",'
        f'"payload":{run.model_dump_json()}}}\n\n'
    )


async def test_validation_and_not_found_responses_are_not_stored(
    chat_http: tuple[httpx.AsyncClient, Mock],
) -> None:
    client: httpx.AsyncClient
    client, _ = chat_http

    invalid: httpx.Response = await client.get("/api/chats/invalid-uuid")
    missing: httpx.Response = await client.get("/api/unknown-resource")

    assert invalid.status_code == 422
    assert missing.status_code == 404
    for response in (invalid, missing):
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"


async def test_unhandled_errors_also_receive_the_common_api_policy(
    chat_http: tuple[httpx.AsyncClient, Mock],
) -> None:
    client: httpx.AsyncClient
    service: Mock
    client, service = chat_http
    service.snapshot.side_effect = RuntimeError("Internal confidential diagnostic")

    response: httpx.Response = await client.get(f"/api/chats/{CHAT_ID}")

    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_openapi_documents_gateway_errors_with_the_common_json_contract(
    chat_http: tuple[httpx.AsyncClient, Mock],
) -> None:
    client: httpx.AsyncClient
    client, _ = chat_http
    response: httpx.Response = await client.get("/openapi.json")
    responses: dict[str, dict[str, object]] = response.json()["paths"]["/api/chats"]["get"][
        "responses"
    ]

    for status in ("408", "414", "431", "502", "504"):
        content: object = responses[status]["content"]
        assert isinstance(content, dict)
        json_content: object = content["application/json"]
        assert isinstance(json_content, dict)
        assert json_content["schema"] == {"$ref": "#/components/schemas/ApiFailure"}
        headers: object = responses[status]["headers"]
        assert isinstance(headers, dict)
        assert headers["Cache-Control"] == {
            "schema": {"type": "string", "const": "private, no-store"}
        }
