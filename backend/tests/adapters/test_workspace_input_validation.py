from collections.abc import AsyncIterator
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from solution_architect_ai.di.main import create_app
from solution_architect_ai.presentation.api_models import DocumentErrorView

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


@pytest.fixture(name="client")
async def workspace_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path))
    app: FastAPI = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http_client:
        try:
            yield http_client
        finally:
            await app.state.dishka_container.close()


async def test_run_rejects_blank_content(client: httpx.AsyncClient) -> None:
    response: httpx.Response = await client.post(
        f"/api/chats/{uuid4()}/runs", json={"command_id": str(uuid4()), "content": " "}
    )
    assert response.status_code == 422
    assert [(item["loc"], item["type"]) for item in response.json()["detail"]] == [
        (["body", "content"], "string_too_short")
    ]


async def test_chat_rejects_blank_title(client: httpx.AsyncClient) -> None:
    response: httpx.Response = await client.patch(f"/api/chats/{uuid4()}", json={"title": " "})
    assert response.status_code == 422
    assert [(item["loc"], item["type"]) for item in response.json()["detail"]] == [
        (["body", "title"], "string_too_short")
    ]


@pytest.mark.parametrize(
    ("operation_id", "filename", "field", "error"),
    [
        ("invalid", "brd.txt", "operation_id", "uuid_parsing"),
        ("10000000-0000-4000-8000-000000000099", "x" * 256, "filename", "string_too_long"),
    ],
)
async def test_upload_rejects_invalid_query(
    client: httpx.AsyncClient, operation_id: str, filename: str, field: str, error: str
) -> None:
    response: httpx.Response = await client.post(
        "/api/documents",
        params={"operation_id": operation_id, "filename": filename},
        content=b"x",
    )
    assert response.status_code == 422
    assert [(item["loc"], item["type"]) for item in response.json()["detail"]] == [
        (["query", field], error)
    ]


@pytest.mark.parametrize(
    ("path", "location", "field"),
    [
        ("/api/tasks/not-a-uuid/documents", "path", "task_id"),
        (
            "/api/tasks/10000000-0000-4000-8000-000000000099/overview?run_id=invalid",
            "query",
            "run_id",
        ),
    ],
)
async def test_task_read_rejects_invalid_identity(
    client: httpx.AsyncClient, path: str, location: str, field: str
) -> None:
    response: httpx.Response = await client.get(path)
    assert response.status_code == 422
    assert [(item["loc"], item["type"]) for item in response.json()["detail"]] == [
        ([location, field], "uuid_parsing")
    ]


@pytest.mark.parametrize(
    ("filename", "mime", "content", "status", "code"),
    [
        ("../private.txt", "text/plain", b"x", 422, "invalid_filename"),
        ("image.png", "image/png", b"x", 415, "unsupported_format"),
        ("brd.md", "image/png", b"x", 415, "invalid_mime"),
        ("brd.txt", "text/plain", b"\x00", 422, "invalid_text_encoding"),
        ("brd.txt", "text/plain", b"", 422, "empty_document"),
    ],
)
async def test_untrusted_upload_returns_typed_actionable_error(
    client: httpx.AsyncClient,
    filename: str,
    mime: str,
    content: bytes,
    status: int,
    code: str,
) -> None:
    response: httpx.Response = await client.post(
        "/api/documents",
        params={"operation_id": str(uuid4()), "filename": filename},
        headers={"Content-Type": mime},
        content=content,
    )
    assert response.status_code == status
    assert DocumentErrorView.model_validate_json(response.content, strict=True).code == code
