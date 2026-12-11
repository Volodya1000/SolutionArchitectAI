from pathlib import Path

import httpx
import pytest
from dishka import AsyncContainer, make_async_container

from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import LLM
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.discussions import DiscussionProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.infrastructure.llm.chat import LangChainLLM
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel


@pytest.mark.anyio
async def test_llm_adapters_share_transport_and_close_it_with_container(tmp_path: Path) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(
        AppProvider(), DocumentProvider(), ExtractionProvider(), context={Settings: settings}
    )
    async with container:
        chat: LLM = await container.get(LLM)
        structured: StructuredOutputGenerator = await container.get(StructuredOutputGenerator)
        assert isinstance(chat, LangChainLLM)
        assert isinstance(structured.structured_model, LangChainStructuredModel)
        assert chat.model.http_client is structured.structured_model.model.http_client
        assert chat.model.http_async_client is structured.structured_model.model.http_async_client
        assert chat.model.http_client is not None
        assert chat.model.http_async_client is not None
        assert not chat.model.http_client.is_closed
        assert not chat.model.http_async_client.is_closed
    assert chat.model.http_client.is_closed
    assert chat.model.http_async_client.is_closed


@pytest.mark.anyio
@pytest.mark.parametrize("trust_env", [False, True])
async def test_llm_transport_respects_environment_ca_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trust_env: bool
) -> None:
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing-ca.pem"))
    monkeypatch.setenv("SAA_LLM__TRUST_ENV", str(trust_env).lower())
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(AppProvider(), context={Settings: settings})
    async with container:
        if trust_env:
            with pytest.raises(FileNotFoundError):
                await container.get(LLM)
        else:
            assert isinstance(await container.get(LLM), LangChainLLM)


@pytest.mark.anyio
@pytest.mark.parametrize("with_extraction", [False, True])
async def test_base_providers_support_chat_without_discussion(
    tmp_path: Path, with_extraction: bool
) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(
        AppProvider(),
        *([DocumentProvider(), ExtractionProvider()] if with_extraction else []),
        context={Settings: settings},
    )
    async with container:
        assert await container.get(DiscussionContext | None) is None


@pytest.mark.anyio
async def test_discussion_provider_binds_the_optional_chat_context(tmp_path: Path) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(
        AppProvider(),
        DocumentProvider(),
        ExtractionProvider(),
        DiscussionProvider(),
        context={Settings: settings},
    )
    async with container:
        context: DiscussionContext | None = await container.get(DiscussionContext | None)
        assert context is not None


@pytest.mark.anyio
async def test_shared_clients_close_after_exceptional_app_exit(tmp_path: Path) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    container: AsyncContainer = make_async_container(AppProvider(), context={Settings: settings})

    async def fail_with_clients() -> LLMHttpClients:
        async with container:
            shared: LLMHttpClients = await container.get(LLMHttpClients)
            assert await container.get(LLMHttpClients) is shared
            raise RuntimeError("diagnostic failed")

    clients: LLMHttpClients = await container.get(LLMHttpClients)
    with pytest.raises(RuntimeError, match="diagnostic failed"):
        await fail_with_clients()
    assert clients.synchronous.is_closed
    assert clients.asynchronous.is_closed


@pytest.mark.anyio
async def test_sync_client_closes_if_async_client_construction_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    synchronous: httpx.Client = httpx.Client(trust_env=False)

    def sync_client(*, trust_env: bool) -> httpx.Client:
        assert not trust_env
        return synchronous

    def fail_async_client(*, trust_env: bool) -> httpx.AsyncClient:
        assert not trust_env
        raise RuntimeError("async client setup failed")

    monkeypatch.setattr("solution_architect_ai.di.providers.app.httpx.Client", sync_client)
    monkeypatch.setattr(
        "solution_architect_ai.di.providers.app.httpx.AsyncClient", fail_async_client
    )
    container: AsyncContainer = make_async_container(AppProvider(), context={Settings: settings})
    async with container:
        with pytest.raises(RuntimeError, match="async client setup failed"):
            await container.get(LLMHttpClients)
    assert synchronous.is_closed
