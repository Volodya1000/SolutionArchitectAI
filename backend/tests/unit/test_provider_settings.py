from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from dishka import AsyncContainer
from fastapi import FastAPI
from pydantic import SecretStr, ValidationError

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.models.inbound.providers import NewProvider, SelectProvider
from solution_architect_ai.application.services.provider_service import ProviderService
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.model_settings import configured_profile
from solution_architect_ai.infrastructure.llm.provider_store import LocalProviderStore

_KEY: Final[str] = "synthetic-provider-password"


def provider(url: str = "https://model.example.org/api/v1/") -> NewProvider:
    return NewProvider(name="Example", base_url=url, model="example-model", api_key=SecretStr(_KEY))


def test_save_does_not_switch_or_expose_key_and_selection_survives_restart(tmp_path: Path) -> None:
    store: LocalProviderStore = LocalProviderStore(tmp_path)
    default: LLMSettings = LLMSettings()
    store.add(provider())
    assert configured_profile(store, default) == default
    assert _KEY not in store.catalog().model_dump_json()
    assert _KEY not in repr(provider())

    store.select(store.catalog().providers[0].id)
    active: LLMSettings = configured_profile(LocalProviderStore(tmp_path), default)
    assert active.model == "example-model"
    assert active.base_url == "https://model.example.org/api/v1"
    assert active.api_key == SecretStr(_KEY)
    assert active.connection_mode == "external"
    assert default.api_key is None

    store.select(None)
    assert configured_profile(LocalProviderStore(tmp_path), default) == default


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/v1",
        "https://name:pass@example.org/v1",
        "https://example.org/v1?key=value",
        "https://example.org/#fragment",
        "https://example.org/v1/chat/completions",
        "https://127.0.0.1/v1",
        "https://example.org:99999/v1",
        "https://example.org\\@other.example/v1",
    ],
)
def test_reject_unsafe_or_non_base_url(url: str) -> None:
    with pytest.raises(ValidationError):
        provider(url)


@pytest.mark.anyio
async def test_busy_or_stale_switch_preserves_selection_and_allows_recovery(tmp_path: Path) -> None:
    running: bool = True
    restarts: list[bool] = []

    async def busy() -> bool:
        return running

    store: LocalProviderStore = LocalProviderStore(tmp_path)
    service: ProviderService = ProviderService(store, busy, lambda: restarts.append(True))
    key: UUID = service.add(provider()).providers[0].id
    selection: SelectProvider = SelectProvider(id=key, expected_active_id=None)
    with pytest.raises(Conflict, match="provider_busy"):
        await service.activate(selection)
    running = False
    with pytest.raises(Conflict, match="provider_changed"):
        await service.activate(SelectProvider(id=key, expected_active_id=uuid4()))
    assert not restarts
    assert store.catalog().active_id is None

    await service.activate(selection)
    assert restarts == [True]
    assert LocalProviderStore(tmp_path).catalog().active_id == key


def test_cannot_overwrite_or_remove_active_credentials(tmp_path: Path) -> None:
    store: LocalProviderStore = LocalProviderStore(tmp_path)
    store.add(provider())
    key: UUID = store.catalog().providers[0].id
    store.select(key)
    with pytest.raises(ValueError, match="duplicate_provider"):
        store.add(provider("https://other.example.org/v1"))
    with pytest.raises(ValueError, match="active_provider"):
        store.remove(key)
    assert LocalProviderStore(tmp_path).catalog().active_id == key
    store.select(None)
    store.remove(key)
    assert LocalProviderStore(tmp_path).catalog().providers == ()


@pytest.mark.anyio
async def test_provider_http_never_echoes_invalid_secrets_or_accepts_cross_site_requests() -> None:
    app: FastAPI = create_app()
    container: AsyncContainer = app.state.dishka_container
    headers: dict[str, str] = {
        "X-SAA-UI-Host": "localhost:8000",
        "Origin": "http://localhost:8000",
        "Sec-Fetch-Site": "same-origin",
    }
    path: str = "/api/model/providers"
    try:
        client: httpx.AsyncClient
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000"
        ) as client:
            response: httpx.Response = await client.post(
                path, headers=headers, json={"api_key": _KEY + " invalid"}
            )
            assert response.status_code == 422
            assert response.json() == {"code": "invalid_provider"}
            assert _KEY not in response.text
            denied: httpx.Response = await client.post(
                path, headers={**headers, "Origin": "https://other.example"}, json={}
            )
            assert denied.status_code == 403
            disabled: httpx.Response = await client.get(path, headers=headers)
            assert disabled.status_code == 403
    finally:
        await container.close()
