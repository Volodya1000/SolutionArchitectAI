import asyncio
import json
from collections.abc import AsyncIterator
from typing import Final
from unittest.mock import Mock
from uuid import UUID

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from fastapi import FastAPI
from starlette.types import Message
from starlette.types import Scope as HttpScope

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.sketch_models import SketchCommand, SketchView
from solution_architect_ai.application.protocols.inbound.sketch_protocols import TaskSketchFactory
from solution_architect_ai.application.services.sketch_service import SketchService
from solution_architect_ai.di.main import create_app

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]
TASK: Final[UUID] = UUID(int=1)
CHAT: Final[UUID] = UUID(int=2)
COMMAND: Final[dict[str, object]] = {
    "operation_id": str(UUID(int=3)),
    "source": {"kind": "draft", "version": 1, "digest": "a" * 64},
    "kind": "data_flow",
    "instruction": "Draw data movement",
}


class BoundaryFactory:
    def __init__(self, service: SketchService) -> None:
        self.service: SketchService = service
        self.calls: list[tuple[UUID, bool]] = []

    async def for_task(self, task_id: UUID, *, write: bool = False) -> SketchService:
        self.calls.append((task_id, write))
        return self.service


class BoundaryProvider(Provider):
    def __init__(self, factory: BoundaryFactory) -> None:
        super().__init__()
        self.factory: BoundaryFactory = factory

    @provide(scope=Scope.APP)
    def sketches(self) -> TaskSketchFactory:
        return self.factory


@pytest.fixture(name="sketch_http")
async def sketch_http_fixture() -> AsyncIterator[tuple[FastAPI, Mock, BoundaryFactory]]:
    app: FastAPI = create_app()
    original: AsyncContainer = app.state.dishka_container
    service: Mock = Mock(spec=SketchService)
    factory: BoundaryFactory = BoundaryFactory(service)
    container: AsyncContainer = make_async_container(BoundaryProvider(factory))
    app.state.dishka_container = container
    try:
        yield app, service, factory
    finally:
        await container.close()
        await original.close()


async def test_sketch_http_uses_task_write_authorization_and_translates_failure(
    sketch_http: tuple[FastAPI, Mock, BoundaryFactory],
) -> None:
    app: FastAPI
    service: Mock
    factory: BoundaryFactory
    app, service, factory = sketch_http
    service.create.side_effect = ArchitectureFailure("sketch_operation_conflict", "Changed request")
    service.history.return_value = ()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        failed: httpx.Response = await client.post(
            f"/api/tasks/{TASK}/chats/{CHAT}/sketches", json=COMMAND
        )
        history: httpx.Response = await client.get(f"/api/tasks/{TASK}/chats/{CHAT}/sketches")
    assert failed.status_code == 409
    assert failed.json() == {"code": "sketch_operation_conflict", "message": "Changed request"}
    assert history.json() == []
    assert factory.calls == [(TASK, True), (TASK, False)]
    service.create.assert_awaited_once_with(CHAT, SketchCommand.model_validate(COMMAND))


async def test_http_disconnect_cancels_generation_and_joins_request_work(
    sketch_http: tuple[FastAPI, Mock, BoundaryFactory],
) -> None:
    app: FastAPI
    service: Mock
    app, service, _ = sketch_http
    started: asyncio.Event = asyncio.Event()
    cancelled: asyncio.Event = asyncio.Event()

    async def blocked(_chat: UUID, _command: SketchCommand) -> SketchView:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
        raise AssertionError("Cancelled generation cannot produce an artifact")

    service.create.side_effect = blocked
    body_sent: bool = False

    async def receive() -> Message:
        nonlocal body_sent
        if not body_sent:
            body_sent = True
            return {"type": "http.request", "body": json.dumps(COMMAND).encode()}
        await started.wait()
        return {"type": "http.disconnect"}

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    scope: HttpScope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": f"/api/tasks/{TASK}/chats/{CHAT}/sketches",
        "raw_path": f"/api/tasks/{TASK}/chats/{CHAT}/sketches".encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
        "server": ("test", 80),
        "client": ("test", 1),
    }
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(app(scope, receive, send), timeout=2)
    assert cancelled.is_set()
    assert not sent
