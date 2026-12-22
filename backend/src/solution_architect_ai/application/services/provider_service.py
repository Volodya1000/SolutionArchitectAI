from collections.abc import Awaitable, Callable
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.inbound.providers import (
    NewProvider,
    ProviderCatalog,
    ProviderConnection,
    SelectProvider,
)
from solution_architect_ai.application.protocols.outbound.provider_protocols import ProviderStore


class ProviderService:
    def __init__(
        self,
        store: ProviderStore | None,
        busy: Callable[[], Awaitable[bool]],
        restart: Callable[[], None] | None,
        discover: Callable[[ProviderConnection], Awaitable[list[str]]] | None = None,
    ) -> None:
        self.store: ProviderStore | None = store
        self.busy: Callable[[], Awaitable[bool]] = busy
        self.restart: Callable[[], None] | None = restart
        self.switching: bool = False
        self.discover: Callable[[ProviderConnection], Awaitable[list[str]]] | None = discover

    async def models(self, connection: ProviderConnection) -> list[str]:
        self._available()
        if self.discover is None:
            raise PermissionDenied
        try:
            return await self.discover(connection)
        except ValueError:
            raise Conflict("model_list_unavailable") from None

    def _available(self) -> ProviderStore:
        if self.store is None:
            raise PermissionDenied
        if self.switching:
            raise Conflict("provider_switching")
        return self.store

    def catalog(self) -> ProviderCatalog:
        return self._available().catalog()

    def add(self, command: NewProvider) -> ProviderCatalog:
        store: ProviderStore = self._available()
        if len(store.catalog().providers) >= 32:
            raise Conflict("provider_limit")
        try:
            store.add(command)
        except ValueError:
            raise Conflict("provider_duplicate") from None
        return store.catalog()

    def remove(self, provider_id: UUID) -> ProviderCatalog:
        store: ProviderStore = self._available()
        try:
            store.remove(provider_id)
        except ValueError:
            raise Conflict("provider_unavailable") from None
        return store.catalog()

    async def activate(self, selection: SelectProvider) -> ProviderCatalog:
        if self.restart is None:
            raise PermissionDenied
        store: ProviderStore = self._available()
        if not needs_switch(store.catalog(), selection):
            return store.catalog()
        self.switching = True
        try:
            if await self.busy():
                raise Conflict("provider_busy")
            store.select(selection.id)
            self.restart()
        except ValueError:
            self.switching = False
            raise Conflict("provider_unavailable") from None
        except BaseException:
            self.switching = False
            raise
        return store.catalog()


def needs_switch(catalog: ProviderCatalog, selection: SelectProvider) -> bool:
    if catalog.active_id != selection.expected_active_id:
        raise Conflict("provider_changed")
    return selection.id != catalog.active_id
