import asyncio
import re
from typing import Final

import httpx
from pydantic import BaseModel, ValidationError

from solution_architect_ai.application.models.inbound.providers import ProviderConnection

_MAX_BYTES: Final = 2_000_000


class ModelItem(BaseModel):
    id: str


class ModelPage(BaseModel):
    data: list[ModelItem]
    has_more: bool = False


async def list_provider_models(
    client: httpx.AsyncClient, connection: ProviderConnection
) -> list[str]:
    try:
        async with asyncio.timeout(15):
            return await read_models(client, connection)
    except (httpx.HTTPError, TimeoutError, ValidationError):
        raise ValueError("model_list_unavailable") from None


async def _read_page(
    client: httpx.AsyncClient,
    connection: ProviderConnection,
    params: dict[str, str],
    remaining: int,
) -> tuple[ModelPage, int]:
    async with client.stream(
        "GET",
        connection.base_url + "/models",
        params=params,
        headers={"Authorization": "Bearer " + connection.api_key.get_secret_value()},
        follow_redirects=False,
    ) as response:
        response.raise_for_status()
        data: bytearray = bytearray()
        block: bytes
        async for block in response.aiter_bytes():
            remaining -= len(block)
            if remaining < 0:
                raise ValueError("model_list_too_large")
            data.extend(block)
    return ModelPage.model_validate_json(data), remaining


async def read_models(client: httpx.AsyncClient, connection: ProviderConnection) -> list[str]:
    ids: set[str] = set()
    params: dict[str, str] = {}
    remaining: int = _MAX_BYTES
    for _ in range(8):
        page: ModelPage
        page, remaining = await _read_page(client, connection, params, remaining)
        ids.update(
            item.id
            for item in page.data
            if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,159}", item.id)
            and connection.api_key.get_secret_value() not in item.id
        )
        if not page.has_more:
            return sorted(ids)
        if not page.data or page.data[-1].id not in ids:
            break
        params = {"after": page.data[-1].id}
    raise ValueError("model_list_incomplete")
