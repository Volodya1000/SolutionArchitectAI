from collections.abc import AsyncGenerator
from dataclasses import dataclass, replace
from functools import partial
from uuid import UUID

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.publication_models import ArchitectureOperation
from solution_architect_ai.application.models.task_models import (
    CreateTask,
    ProjectScope,
    RepositoryScope,
    TaskBinding,
)
from solution_architect_ai.application.protocols.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
    TaskArchitectureAnalysisFactory,
    TaskArchitectureFactory,
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.protocols.publication_events import (
    PublicationEvents,
    PublicationObserver,
)
from solution_architect_ai.application.protocols.store_context_protocols import StoreContext
from solution_architect_ai.application.protocols.task_protocols import TaskStore
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
    PublicationRuntime,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.draft_base_service import DraftBaseService
from solution_architect_ai.application.services.source_pin_service import SourcePinService
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.application.workflows.architecture_recovery import ArchitectureRecovery
from solution_architect_ai.application.workflows.publication_runner import PublicationRunner
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext
from solution_architect_ai.persistence.tasks.store import SqlAlchemyTaskStore


@dataclass(frozen=True, slots=True)
class ArchitectureTaskContext:
    binding: TaskBinding
    actor: ActorContext
    store_context: StoreContext[ArchitectureStore]


class ScopedArchitectureFactory:
    async def provision_project(self, project_id: UUID) -> str:
        project: ProjectScope = await self.task_service.project_scope(project_id)
        scope: RepositoryScope = RepositoryScope(project.workspace_id, project.repository_id)
        context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=self.actor)
        )
        store: ArchitectureStore
        async with context.open() as store:
            ready: bool = await store.publication.repository_is_ready(scope.workspace_id)
        head: str = (
            await self.runtime.repository.read_head(scope, "refs/heads/main")
            if ready
            else await self.runtime.repository.provision(
                scope, ArchitectureModel(scope.workspace_id, "Workspace architecture")
            )
        )
        async with context.open() as store:
            await store.publication.mark_repository_ready(scope.workspace_id)
        return head

    def __init__(
        self,
        database_sessions: async_sessionmaker[AsyncSession],
        codec: ArchitectureCodec,
        actor: ActorContext,
        task_service: TaskService,
        source_pins: SourcePinService,
        runtime: PublicationRuntime,
    ) -> None:
        self.database_sessions: async_sessionmaker[AsyncSession] = database_sessions
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor
        self.task_service: TaskService = task_service
        self.source_pins: SourcePinService = source_pins
        self.runtime: PublicationRuntime = runtime

    async def create_task(self, project_id: UUID, command: CreateTask) -> TaskBinding:
        scope: ProjectScope = await self.task_service.project_scope(project_id)
        existing: TaskBinding | None = await self.task_service.find_creation(command, scope)
        if existing is None:
            async with self.runtime.lock.acquire(scope.repository_id):
                base: str = await self.runtime.repository.read_head(
                    RepositoryScope(scope.workspace_id, scope.repository_id), "refs/heads/main"
                )
                existing = await self.task_service.prepare(project_id, command, base_main_sha=base)
        service: ArchitecturePublicationService = await self.publication_for_task(existing.task_id)
        return await service.initialize(command.operation_id, command)

    async def pending_publications(self) -> tuple[ArchitectureOperation, ...]:
        context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=self.actor)
        )
        store: ArchitectureStore
        async with context.open() as store:
            return await store.publication.pending_operations(self.task_service.workspace_id)

    async def service_for_recovery(
        self, operation: ArchitectureOperation
    ) -> ArchitecturePublicationService:
        binding: TaskBinding = await self.task_service.authorize(operation.intent.binding.task_id)
        if (binding.workspace_id, binding.repository_id, binding.branch_ref) != (
            operation.intent.binding.workspace_id,
            operation.intent.binding.repository_id,
            operation.intent.binding.branch_ref,
        ):
            raise ValueError("Stored operation scope does not match task")
        actor: ActorContext = operation.intent.actor
        context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
        )
        return ArchitecturePublicationService(context, self.codec, actor, binding, self.runtime)

    async def publication_for_task(self, task_id: UUID) -> ArchitecturePublicationService:
        binding: TaskBinding = await self.task_service.authorize(task_id)
        actor: ActorContext = replace(self.actor, task_id=task_id)
        context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
        )
        return ArchitecturePublicationService(context, self.codec, actor, binding, self.runtime)

    async def for_task(self, task_id: UUID, *, write: bool = False) -> ArchitectureService:
        context: ArchitectureTaskContext = await self._create_task_context(task_id, write=write)
        return self._create_architecture_service(context)

    async def _create_task_context(self, task_id: UUID, *, write: bool) -> ArchitectureTaskContext:
        binding: TaskBinding = await self.task_service.authorize(task_id, write=write)
        actor: ActorContext = replace(self.actor, task_id=task_id)
        store_context: StoreContext[ArchitectureStore] = SqlAlchemyStoreContext(
            self.database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
        )
        return ArchitectureTaskContext(binding, actor, store_context)

    def _create_architecture_service(self, context: ArchitectureTaskContext) -> ArchitectureService:
        return ArchitectureService(
            context.store_context, self.codec, context.actor, context.binding.workspace_id
        )

    async def history_for_task(self, task_id: UUID) -> ArchitectureHistoryService:
        publication: ArchitecturePublicationService = await self.publication_for_task(task_id)
        return ArchitectureHistoryService(
            publication.context,
            publication.binding,
            publication.repository,
            await self.for_task(task_id),
            self.source_pins,
        )

    async def base_for_task(self, task_id: UUID) -> DraftBaseService:
        return DraftBaseService(
            await self.publication_for_task(task_id),
            await self.history_for_task(task_id),
            await self.for_task(task_id),
        )

    async def analysis_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> ArchitectureAnalysisService:
        context: ArchitectureTaskContext = await self._create_task_context(task_id, write=write)
        return ArchitectureAnalysisService(
            context.store_context,
            self.codec,
            context.actor,
            RepositoryScope(context.binding.workspace_id, context.binding.repository_id),
            self.source_pins,
        )


class ArchitectureProvider(Provider):
    @provide(scope=Scope.APP)
    def publication_factory(
        self, factory: ScopedArchitectureFactory
    ) -> TaskArchitecturePublicationFactory:
        return factory

    def __init__(self, observer: PublicationObserver | None = None) -> None:
        super().__init__()
        self.observer: PublicationObserver = observer or PublicationEvents()

    @provide(scope=Scope.APP)
    def publication_observer(self) -> PublicationObserver:
        return self.observer

    @provide(scope=Scope.APP)
    def architecture_recovery(self, factory: ScopedArchitectureFactory) -> ArchitectureRecovery:
        return ArchitectureRecovery(factory)

    @provide(scope=Scope.APP)
    async def publication_runner(self) -> AsyncGenerator[PublicationRunner]:
        runner: PublicationRunner = PublicationRunner()
        try:
            yield runner
        finally:
            await runner.stop()

    @provide(scope=Scope.APP)
    def architecture_repository(
        self, settings: Settings, codec: ArchitectureCodec
    ) -> LocalArchitectureRepository:
        return LocalArchitectureRepository(settings.git.root, codec)

    @provide(scope=Scope.APP)
    def publication_runtime(
        self,
        repository: LocalArchitectureRepository,
        sources: SourcePinService,
        events: PublicationObserver,
        runner: PublicationRunner,
    ) -> PublicationRuntime:
        return PublicationRuntime(repository, repository.lock, sources, events, runner)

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
        runtime: PublicationRuntime,
    ) -> ScopedArchitectureFactory:
        return ScopedArchitectureFactory(
            database_sessions, codec, actor, task_service, source_pins, runtime
        )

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
