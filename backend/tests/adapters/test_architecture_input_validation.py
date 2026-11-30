from typing import Final
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from solution_architect_ai.di.main import create_app

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]


@pytest.mark.parametrize(
    ("method", "suffix", "field"),
    [
        ("PUT", "/architecture-draft", "body"),
        ("POST", "/architecture-draft/commands", "body"),
        ("POST", "/architecture-draft/import-analysis", "body"),
        ("GET", "/architecture-draft/revisions/not-an-int", "path"),
        ("GET", "/architecture-draft/views/not-a-uuid", "path"),
        ("GET", "/architecture/analyses/not-a-uuid/artifacts/A-01", "path"),
        (
            "GET",
            "/architecture/analyses/10000000-0000-4000-8000-000000000099/artifacts/A-99",
            "path",
        ),
        (
            "GET",
            "/architecture-draft/views/10000000-0000-4000-8000-000000000099?version=0",
            "query",
        ),
        (
            "GET",
            "/architecture/analyses/10000000-0000-4000-8000-000000000099/artifacts/A-01?cycle=-1",
            "query",
        ),
    ],
)
async def test_invalid_operation_input_is_reported_before_missing_task(
    method: str, suffix: str, field: str
) -> None:
    app: FastAPI = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.request(
            method, f"/api/tasks/{uuid4()}{suffix}", json={} if method != "GET" else None
        )
        assert response.status_code == 422, response.text
        assert response.json()["detail"][0]["loc"][0] == field
