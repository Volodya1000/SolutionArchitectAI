from pathlib import Path
from typing import Final

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from pydantic import SecretStr

from backend.test_helpers.model_http_clients import model_http_clients
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.presentation.api import create_http_app
from solution_architect_ai.presentation.error_handlers import register_error_handlers

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio
STREAM: Final[str] = (
    'data: {"id":"probe","object":"chat.completion.chunk","created":1,"model":"probe-model","choices":[{"index":0,"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
)


class ProbeTransport(Provider):
    def __init__(self, clients: LLMHttpClients) -> None:
        super().__init__()
        self.clients: LLMHttpClients = clients

    @provide(scope=Scope.APP, override=True)
    def llm_http_clients(self) -> LLMHttpClients:
        return self.clients


@pytest.mark.parametrize(
    ("chat_status", "structured_status", "expected_error", "expected_requests"),
    [
        (200, 200, None, 2),
        (401, 200, "llm_rejected", 1),
        (404, 200, "llm_rejected", 1),
        (200, 400, "unsupported", 2),
        (503, 200, "llm_unavailable", 1),
        (0, 200, "llm_connection", 1),
    ],
)
async def test_probe_has_explicit_budget_no_metadata_no_brd_and_sanitized_errors(
    tmp_path: Path,
    chat_status: int,
    structured_status: int,
    expected_error: str | None,
    expected_requests: int,
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            if chat_status == 0:
                raise httpx.ConnectError("private-test-key must not escape", request=request)
            return httpx.Response(
                chat_status, headers={"content-type": "text/event-stream"}, content=STREAM
            )
        return httpx.Response(
            structured_status,
            json={
                "id": "probe",
                "object": "chat.completion",
                "created": 1,
                "model": "probe-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": '{"count":7}'},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    async with model_http_clients(respond) as clients:
        container: AsyncContainer = make_async_container(
            AppProvider(),
            DocumentProvider(),
            ExtractionProvider(),
            ProbeTransport(LLMHttpClients(clients.synchronous, clients.asynchronous)),
            context={
                Settings: Settings(
                    config_root=tmp_path,
                    mode="test",
                    llm=LLMSettings(
                        model="probe-model",
                        base_url="https://probe.invalid/v1",
                        api_key=SecretStr("private-test-key"),
                        structured_mode="native_json_schema",
                        output_limit=512,
                    ),
                )
            },
        )
        app: FastAPI = create_http_app()
        register_error_handlers(app)
        setup_dishka(container, app)
        try:
            client: httpx.AsyncClient
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                info: httpx.Response = await client.get("/api/model/connection")
                assert info.status_code == 200
                digest: str = info.json()["config_digest"]
                assert len(digest) == 64
                assert info.json() == {
                    "config_digest": digest,
                    "model": "probe-model",
                    "endpoint": "https://probe.invalid/v1",
                    "mode": "external",
                    "structured_mode": "native_json_schema",
                    "output_limit": 512,
                }
                assert not requests
                blocked: httpx.Response = await client.post(
                    "/api/model/check",
                    json={
                        "model": "probe-model",
                        "endpoint": "https://probe.invalid/v1",
                        "authorized_requests": 0,
                        "config_digest": digest,
                    },
                )
                assert blocked.status_code == 422
                assert not requests
                blocked = await client.post(
                    "/api/model/check",
                    json={
                        "model": "probe-model",
                        "endpoint": "https://probe.invalid/v1",
                        "authorized_requests": 2,
                        "config_digest": "outdated-profile",
                    },
                )
                assert blocked.status_code == 409
                assert not requests
                result: httpx.Response = await client.post(
                    "/api/model/check",
                    json={
                        "model": "probe-model",
                        "endpoint": "https://probe.invalid/v1",
                        "authorized_requests": 2,
                        "config_digest": digest,
                    },
                )
                assert result.status_code == 200
                assert result.json() == {
                    "chat_ok": chat_status == 200,
                    "structured_ok": expected_error is None,
                    "requests": expected_requests,
                    "error": expected_error,
                }
                assert "private-test-key" not in result.text + info.text
                assert len(requests) == expected_requests
                assert [item.url.path for item in requests] == [
                    "/v1/chat/completions"
                ] * expected_requests
                assert all(item.method == "POST" for item in requests)
                assert b"Reply with exactly: OK" in requests[0].content
                if expected_requests == 2:
                    assert b"count" in requests[1].content
                    assert b"json_schema" in requests[1].content
        finally:
            await container.close()
