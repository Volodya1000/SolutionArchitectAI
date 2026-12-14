from collections.abc import AsyncGenerator
from dataclasses import replace
from functools import partial
from uuid import UUID

from dishka import Provider, Scope, alias, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.workflows.architecture_recovery import (
    ArchitectureRecovery,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitectureAnalysisFactory,
    TaskArchitectureFactory,
    TaskArchitecturePublicationFactory,
    TaskCheckFactory,
    TaskDecisionMemoryFactory,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.architecture_recovery_protocols import (
    RecoveryFactory,
)
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.protocols.outbound.publication_runner_protocols import (
    PublicationCommandRunner,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.check_service import CheckService
from solution_architect_ai.application.services.decision_memory_service import DecisionMemoryService
from solution_architect_ai.application.services.draft_base_service import DraftBaseService
from solution_architect_ai.application.services.task_service import TaskAccess, TaskService
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.infrastructure.concurrency.publication_events import PublicationEvents
from solution_architect_ai.infrastructure.concurrency.publication_runner import (
    AsyncioPublicationRunner,
)
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.infrastructure.workers.architecture_recovery_worker import (
    ArchitectureRecoveryWorker,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext
from solution_architect_ai.persistence.tasks.store import SqlAlchemyTaskStore


class TaskContextResolver:
    def __init__(
        self,
        database_sessions: async_sessionmaker[AsyncSession],
        actor: ActorContext,
        task_service: TaskService,
    ) -> None:
        self._sessions: async_sessionmaker[AsyncSession] = database_sessions
        self._actor: ActorContext = actor
        self._tasks: TaskService = task_service

    async def resolve(
        self, task_id: UUID, access: TaskAccess
    ) -> ArchitectureTaskContext[ArchitectureStore]:
        binding: TaskBinding = await self._tasks.authorize(task_id, access)
        return self._bind(binding, replace(self._actor, task_id=binding.task_id))

    async def resolve_for_recovery(
        self, operation: ArchitectureOperation
    ) -> ArchitectureTaskContext[ArchitectureStore]:
        binding: TaskBinding = await self._tasks.authorize_recovery(operation.intent.binding)
        return self._bind(binding, operation.intent.actor)

    def _bind(
        self, binding: TaskBinding, actor: ActorContext
    ) -> ArchitectureTaskContext[ArchitectureStore]:
        return ArchitectureTaskContext(
            binding,
            actor,
            SqlAlchemyStoreContext(
                self._sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
            ),
        )


class ScopedArchitectureFactory:
    def __init__(
        self,
        resolver: TaskContextResolver,
        codec: ArchitectureCodec,
        runtime: PublicationRuntime,
    ) -> None:
        self._resolver: TaskContextResolver = resolver
        self._codec: ArchitectureCodec = codec
        self._runtime: PublicationRuntime = runtime

    async def service_for_recovery(
        self, operation: ArchitectureOperation
    ) -> ArchitecturePublicationService:
        context: ArchitectureTaskContext[
            ArchitectureStore
        ] = await self._resolver.resolve_for_recovery(operation)
        return self._publication(context)

    async def publication_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> ArchitecturePublicationService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.WRITE if write else TaskAccess.READ
        )
        return self._publication(context)

    def _publication(
        self, context: ArchitectureTaskContext[ArchitectureStore]
    ) -> ArchitecturePublicationService:
        return ArchitecturePublicationService(
            context.store_context, self._codec, context.actor, context.binding, self._runtime
        )

    async def for_task(self, task_id: UUID, *, write: bool = False) -> ArchitectureService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.DRAFT_WRITE if write else TaskAccess.READ
        )
        return ArchitectureService(
            context.store_context, self._codec, context.actor, context.binding.workspace_id
        )

    async def memory_for_task(self, task_id: UUID) -> DecisionMemoryService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.READ
        )
        return DecisionMemoryService(context.store_context, self._codec, context.actor.task_id)

    async def history_for_task(self, task_id: UUID) -> ArchitectureHistoryService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.READ
        )
        return ArchitectureHistoryService(
            context, self._codec, self._runtime.repository, self._runtime.sources
        )

    async def base_for_task(self, task_id: UUID, *, write: bool = False) -> DraftBaseService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.WRITE if write else TaskAccess.READ
        )
        return DraftBaseService(context, self._codec, self._runtime.repository, self._runtime.lock)

    async def checks_for_task(self, task_id: UUID, *, write: bool = False) -> CheckService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.DRAFT_WRITE if write else TaskAccess.READ
        )
        return CheckService(context, self._codec, self._runtime.sources)

    async def analysis_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> ArchitectureAnalysisService:
        context: ArchitectureTaskContext[ArchitectureStore] = await self._resolver.resolve(
            task_id, TaskAccess.DRAFT_WRITE if write else TaskAccess.READ
        )
        return ArchitectureAnalysisService(
            context.store_context, self._codec, context.actor, context.scope, self._runtime.sources
        )


class ArchitectureProvider(Provider):
    scope: Scope = Scope.APP
    resolver: CompositeDependencySource = provide(TaskContextResolver)
    scoped_architecture_factory: CompositeDependencySource = provide(ScopedArchitectureFactory)
    draft_factory: CompositeDependencySource = alias(
        ScopedArchitectureFactory, provides=TaskArchitectureFactory
    )
    check_factory: CompositeDependencySource = alias(
        ScopedArchitectureFactory, provides=TaskCheckFactory
    )
    analysis_factory: CompositeDependencySource = alias(
        ScopedArchitectureFactory, provides=TaskArchitectureAnalysisFactory
    )
    publication_factory: CompositeDependencySource = alias(
        ScopedArchitectureFactory, provides=TaskArchitecturePublicationFactory
    )
    memory_factory: CompositeDependencySource = alias(
        ScopedArchitectureFactory, provides=TaskDecisionMemoryFactory
    )
    recovery_factory: CompositeDependencySource = alias(
        ScopedArchitectureFactory, provides=RecoveryFactory
    )
    architecture_recovery: CompositeDependencySource = provide(ArchitectureRecovery)
    architecture_recovery_worker: CompositeDependencySource = provide(ArchitectureRecoveryWorker)
    architecture_repository_port: CompositeDependencySource = alias(
        LocalArchitectureRepository, provides=ArchitectureRepository
    )
    source_pin_service: CompositeDependencySource = provide(SourcePinService)
    architecture_codec: CompositeDependencySource = provide(
        JsonArchitectureCodec, provides=ArchitectureCodec
    )

    def __init__(self, observer: PublicationObserver | None = None) -> None:
        super().__init__()
        self.observer: PublicationObserver = observer or PublicationEvents()

    @provide(scope=Scope.APP)
    def publication_observer(self) -> PublicationObserver:
        return self.observer

    @provide(scope=Scope.APP)
    async def publication_runner(self) -> AsyncGenerator[PublicationCommandRunner]:
        runner: AsyncioPublicationRunner = AsyncioPublicationRunner()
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
        runner: PublicationCommandRunner,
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
    def workspace_publications(
        self,
        database_sessions: async_sessionmaker[AsyncSession],
        actor: ActorContext,
        task_store: StoreContext[TaskStore],
        runtime: PublicationRuntime,
        factory: ScopedArchitectureFactory,
        settings: Settings,
    ) -> WorkspacePublicationService:
        if settings.local_actor.workspace_id is None:
            raise ValueError("Architecture access requires a configured server Workspace")
        return WorkspacePublicationService(
            SqlAlchemyStoreContext(
                database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
            ),
            task_store,
            actor,
            settings.local_actor.workspace_id,
            runtime,
            factory.publication_for_task,
        )
