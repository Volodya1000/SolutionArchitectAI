from dataclasses import replace
from functools import partial
from uuid import UUID

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.task_models import RepositoryScope, TaskBinding
from solution_architect_ai.application.protocols.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
    TaskArchitectureAnalysisFactory,
    TaskArchitectureFactory,
)
from solution_architect_ai.application.protocols.store_context_protocols import StoreContext
from solution_architect_ai.application.protocols.task_protocols import TaskStore
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.source_pin_service import SourcePinService
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext
from solution_architect_ai.persistence.tasks.store import SqlAlchemyTaskStore


class ScopedArchitectureFactory:
    def __init__(
        self,
        database_sessions: async_sessionmaker[AsyncSession],
        codec: ArchitectureCodec,
        actor: ActorContext,
        task_service: TaskService,
        source_pins: SourcePinService,
    ) -> None:
        self.database_sessions: async_sessionmaker[AsyncSession] = database_sessions
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor
        self.task_service: TaskService = task_service
        self.source_pins: SourcePinService = source_pins

    async def for_task(self, task_id: UUID, *, write: bool = False) -> ArchitectureService:
        binding: TaskBinding = await self.task_service.authorize(task_id, write=write)
        actor: ActorContext = replace(self.actor, task_id=task_id)
        context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
        )
        return ArchitectureService(context, self.codec, actor, binding.workspace_id)

    async def analysis_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> ArchitectureAnalysisService:
        binding: TaskBinding = await self.task_service.authorize(task_id, write=write)
        actor: ActorContext = replace(self.actor, task_id=task_id)
        context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
        )
        return ArchitectureAnalysisService(
            context,
            self.codec,
            actor,
            RepositoryScope(binding.workspace_id, binding.repository_id),
            self.source_pins,
        )


class ArchitectureProvider(Provider):
    @provide(scope=Scope.APP)
    def task_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[TaskStore]:
        return SqlAlchemyStoreContext(database_sessions, partial(SqlAlchemyTaskStore, actor=actor))

    @provide(scope=Scope.APP)
    def task_service(
        self, store_context: StoreContext[TaskStore], actor: ActorContext, settings: Settings
    ) -> TaskService:
        if settings.local_actor.workspace_id is None:
            raise ValueError("Architecture access requires a configured server Workspace")
        return TaskService(store_context, actor, settings.local_actor.workspace_id)

    @provide(scope=Scope.APP)
    def scoped_architecture_factory(
        self,
        database_sessions: async_sessionmaker[AsyncSession],
        codec: ArchitectureCodec,
        actor: ActorContext,
        task_service: TaskService,
        source_pins: SourcePinService,
    ) -> ScopedArchitectureFactory:
        return ScopedArchitectureFactory(database_sessions, codec, actor, task_service, source_pins)

    @provide(scope=Scope.APP)
    def task_architecture_factory(
        self, factory: ScopedArchitectureFactory
    ) -> TaskArchitectureFactory:
        return factory

    @provide(scope=Scope.APP)
    def task_architecture_analysis_factory(
        self, factory: ScopedArchitectureFactory
    ) -> TaskArchitectureAnalysisFactory:
        return factory

    @provide(scope=Scope.APP)
    def source_pin_service(self, documents: DocumentService) -> SourcePinService:
        return SourcePinService(documents)

    @provide(scope=Scope.APP)
    def architecture_codec(self) -> ArchitectureCodec:
        return JsonArchitectureCodec()
