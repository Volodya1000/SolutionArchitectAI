from collections.abc import AsyncGenerator
from uuid import UUID

import httpx
from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskDiagramFactory
from solution_architect_ai.application.protocols.outbound.diagram_protocols import (
    DiagramRenderer,
    DiagramStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.diagram_service import DiagramService
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.architecture import ScopedArchitectureFactory
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from solution_architect_ai.persistence.diagrams import SqlAlchemyDiagramStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ScopedDiagramFactory:
    def __init__(
        self,
        architecture: ScopedArchitectureFactory,
        stores: StoreContext[DiagramStore],
        renderer: DiagramRenderer,
    ) -> None:
        self.architecture: ScopedArchitectureFactory = architecture
        self.stores: StoreContext[DiagramStore] = stores
        self.renderer: DiagramRenderer = renderer

    async def for_task(self, task_id: UUID) -> DiagramService:
        return DiagramService(
            await self.architecture.for_task(task_id),
            await self.architecture.history_for_task(task_id),
            self.stores,
            self.renderer,
        )


class DiagramProvider(Provider):
    @provide(scope=Scope.APP)
    async def renderer(self, settings: Settings) -> AsyncGenerator[DiagramRenderer]:
        async with httpx.AsyncClient(trust_env=False) as client:
            yield PlantUMLRenderer(client, settings.plantuml.base_url)

    @provide(scope=Scope.APP)
    def diagram_stores(
        self, sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[DiagramStore]:
        return SqlAlchemyStoreContext(sessions, SqlAlchemyDiagramStore)

    @provide(scope=Scope.APP)
    def diagram_factory(
        self,
        architecture: ScopedArchitectureFactory,
        stores: StoreContext[DiagramStore],
        renderer: DiagramRenderer,
    ) -> TaskDiagramFactory:
        return ScopedDiagramFactory(architecture, stores, renderer)
