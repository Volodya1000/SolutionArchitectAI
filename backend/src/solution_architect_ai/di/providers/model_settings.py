from collections.abc import Callable
from pathlib import Path

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.models.inbound.providers import ProviderConnection
from solution_architect_ai.application.services.provider_service import ProviderService
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.app import discovery_client
from solution_architect_ai.infrastructure.llm.provider_models import list_provider_models
from solution_architect_ai.infrastructure.llm.provider_store import Entry, LocalProviderStore
from solution_architect_ai.persistence.provider_activity import generation_in_progress


def configured_profile(store: LocalProviderStore, default: LLMSettings) -> LLMSettings:
    entry: Entry | None = store.selected()
    if entry is None:
        return default
    return LLMSettings.model_validate(
        {
            **default.model_dump(),
            "base_url": entry.base_url,
            "model": entry.model,
            "api_key": entry.api_key,
            "connection_mode": "external",
            "trust_env": False,
            "structured_mode": "json_text",
        }
    )


class ModelSettingsProvider(Provider):
    def __init__(self, settings: Settings, restart: Callable[[], None] | None) -> None:
        self.store: LocalProviderStore | None = None
        self.restart: Callable[[], None] | None = restart
        if (
            settings.server.provider_bind in {"127.0.0.1", "::1", "localhost"}
            and settings.local_actor.can_write
        ):
            self.store = LocalProviderStore(Path("/data/providers"), Path("/data/provider-keys"))
            settings.llm = configured_profile(self.store, settings.llm)
        super().__init__()

    @provide(scope=Scope.APP)
    def service(self, sessions: async_sessionmaker[AsyncSession]) -> ProviderService:
        async def busy() -> bool:
            return await generation_in_progress(sessions)

        async def discover(connection: ProviderConnection) -> list[str]:
            async with discovery_client() as client:
                return await list_provider_models(client, connection)

        return ProviderService(self.store, busy, self.restart, discover)
