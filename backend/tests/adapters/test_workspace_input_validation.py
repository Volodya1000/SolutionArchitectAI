from collections.abc import AsyncIterator
from typing import Final
from uuid import uuid4

import httpx
import pytest

from solution_architect_ai.di.main import create_app

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


@pytest.fixture(name="client")
async def workspace_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as http_client:
        yield http_client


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
    assert response.json()["detail"][0]["loc"] == ["body", "title"]


@pytest.mark.parametrize(
    ("operation_id", "filename", "field", "error"),
    [
        ("invalid", "brd.txt", "operation_id", "uuid_parsing"),
        (str(uuid4()), "x" * 256, "filename", "string_too_long"),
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
        (f"/api/tasks/{uuid4()}/overview?run_id=invalid", "query", "run_id"),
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
