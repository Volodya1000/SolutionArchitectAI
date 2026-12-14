from collections.abc import AsyncGenerator
from functools import partial
from uuid import UUID

import httpx
from dishka import Provider, Scope, alias, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.architecture.workspace.diagram_snapshot import (
    DiagramSnapshotReader,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.data_models import ModelDataDiscussion
from solution_architect_ai.application.models.inbound.discussion_models import ModelDataSubject
from solution_architect_ai.application.protocols.inbound.diagram_protocols import (
    TaskDiagramFactory,
    TaskExportFactory,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.diagram_protocols import (
    DiagramGenerator,
    DiagramRenderer,
    DiagramStore,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    ModelDataReader,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.check_service import CheckService
from solution_architect_ai.application.services.diagram_service import DiagramService
from solution_architect_ai.application.services.export_service import ExportService
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.architecture import TaskContextResolver
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from solution_architect_ai.infrastructure.rendering.plantuml_generator import PlantUMLGenerator
from solution_architect_ai.persistence.diagrams import SqlAlchemyDiagramStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ScopedDiagramFactory:
    def __init__(
        self,
        resolver: TaskContextResolver,
        codec: ArchitectureCodec,
        repository: ArchitectureRepository,
        sessions: async_sessionmaker[AsyncSession],
        diagram_generator: DiagramGenerator,
        sources: SourcePinService,
    ) -> None:
        self._sources: SourcePinService = sources
        self._resolver: TaskContextResolver = resolver
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRepository = repository
        self._sessions: async_sessionmaker[AsyncSession] = sessions
        self._diagram_generator: DiagramGenerator = diagram_generator

    async def export_for_task(self, task_id: UUID) -> ExportService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.READ
        )
        return ExportService(
            DiagramSnapshotReader(context, self._codec, self._repository),
            self._codec,
            CheckService(context, self._codec, self._sources),
            self._diagram_generator,
        )

    async def for_task(self, task_id: UUID) -> DiagramService:
        context: ArchitectureTaskContext = await self._resolver.resolve(task_id, TaskAccess.READ)
        diagrams: StoreContext[DiagramStore] = SqlAlchemyStoreContext(
            self._sessions, partial(SqlAlchemyDiagramStore, task_id=context.binding.task_id)
        )
        return DiagramService(
            context, self._codec, self._repository, diagrams, self._diagram_generator
        )


class TaskModelDataReader:
    def __init__(self, factory: TaskDiagramFactory, task_id: UUID) -> None:
        self.factory: TaskDiagramFactory = factory
        self.task_id: UUID = task_id

    async def discussion(self, subject: ModelDataSubject) -> ModelDataDiscussion:
        service: DiagramService = await self.factory.for_task(self.task_id)
        return await service.discussion(subject)


class DiagramProvider(Provider):
    @provide(scope=Scope.APP, override=True)
    def discussion_model_data(
        self, factory: TaskDiagramFactory, actor: ActorContext
    ) -> ModelDataReader | None:
        return TaskModelDataReader(factory, actor.task_id)

    scoped_factory: CompositeDependencySource = provide(ScopedDiagramFactory, scope=Scope.APP)
    diagram_factory: CompositeDependencySource = alias(
        ScopedDiagramFactory, provides=TaskDiagramFactory
    )
    export_factory: CompositeDependencySource = alias(
        ScopedDiagramFactory, provides=TaskExportFactory
    )
    diagram_generator: CompositeDependencySource = provide(
        PlantUMLGenerator, provides=DiagramGenerator, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    async def diagram_renderer(self, settings: Settings) -> AsyncGenerator[DiagramRenderer]:
        async with httpx.AsyncClient(trust_env=False) as http_client:
            yield PlantUMLRenderer(http_client, settings.plantuml.base_url)
