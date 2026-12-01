from collections.abc import AsyncGenerator
from uuid import UUID

import httpx
from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskDiagramFactory
from solution_architect_ai.application.protocols.outbound.diagram_protocols import (
    DiagramGenerator,
    DiagramRenderer,
    DiagramStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.diagram_service import DiagramService
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.architecture import ScopedArchitectureFactory
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from solution_architect_ai.infrastructure.rendering.plantuml_generator import PlantUMLGenerator
from solution_architect_ai.persistence.diagrams import SqlAlchemyDiagramStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ScopedDiagramFactory:
    def __init__(
        self,
        architecture_factory: ScopedArchitectureFactory,
        diagram_store_context: StoreContext[DiagramStore],
        diagram_generator: DiagramGenerator,
    ) -> None:
        self.architecture_factory: ScopedArchitectureFactory = architecture_factory
        self.diagram_store_context: StoreContext[DiagramStore] = diagram_store_context
        self.diagram_generator: DiagramGenerator = diagram_generator

    async def for_task(self, task_id: UUID) -> DiagramService:
        architecture_history_service: ArchitectureHistoryService = (
            await self.architecture_factory.history_for_task(task_id)
        )
        return DiagramService(
            architecture_history_service.architecture_service,
            architecture_history_service,
            self.diagram_store_context,
            self.diagram_generator,
        )


class DiagramProvider(Provider):
    @provide(scope=Scope.APP)
    async def diagram_renderer(self, settings: Settings) -> AsyncGenerator[DiagramRenderer]:
        async with httpx.AsyncClient(trust_env=False) as http_client:
            yield PlantUMLRenderer(http_client, settings.plantuml.base_url)

    @provide(scope=Scope.APP)
    def diagram_generator(self, diagram_renderer: DiagramRenderer) -> DiagramGenerator:
        return PlantUMLGenerator(diagram_renderer)

    @provide(scope=Scope.APP)
    def diagram_store_context(
        self, sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[DiagramStore]:
        return SqlAlchemyStoreContext(sessions, SqlAlchemyDiagramStore)

    @provide(scope=Scope.APP)
    def diagram_factory(
        self,
        architecture_factory: ScopedArchitectureFactory,
        diagram_store_context: StoreContext[DiagramStore],
        diagram_generator: DiagramGenerator,
    ) -> TaskDiagramFactory:
        return ScopedDiagramFactory(architecture_factory, diagram_store_context, diagram_generator)
