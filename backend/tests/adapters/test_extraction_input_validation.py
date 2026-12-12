from collections.abc import AsyncIterator
from typing import Final
from uuid import uuid4

import httpx
import pytest

from solution_architect_ai.di.main import create_app

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


@pytest.fixture(name="client")
async def extraction_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as http_client:
        yield http_client


@pytest.mark.parametrize(
    ("field", "value", "error", "bound"),
    [
        ("limit", 0, "greater_than_equal", {"ge": 1}),
        ("limit", 101, "less_than_equal", {"le": 100}),
        ("offset", -1, "greater_than_equal", {"ge": 0}),
    ],
)
async def test_history_api_rejects_unbounded_pagination(
    client: httpx.AsyncClient, field: str, value: int, error: str, bound: dict[str, int]
) -> None:
    response: httpx.Response = await client.get("/api/extractions/history", params={field: value})
    assert response.status_code == 422
    assert [(item["loc"], item["type"]) for item in response.json()["detail"]] == [
        (["query", field], error)
    ]
    assert response.json()["detail"][0]["ctx"] == bound


async def test_matching_api_requires_explicit_scope(client: httpx.AsyncClient) -> None:
    response: httpx.Response = await client.get(
        "/api/extractions/matching", params={"version_ids": str(uuid4())}
    )
    assert response.status_code == 422
    assert [(item["loc"], item["type"]) for item in response.json()["detail"]] == [
        (["query", "analysis_scope"], "missing")
    ]
