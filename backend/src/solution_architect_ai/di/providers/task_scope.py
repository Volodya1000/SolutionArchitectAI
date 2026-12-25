import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, replace
from functools import partial
from uuid import UUID

from dishka import AsyncContainer, Provider, Scope, alias, make_async_container, provide
from dishka.dependency_source import CompositeDependencySource
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.policies.extraction_policy import ExtractionPolicy
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskDiagramFactory
from solution_architect_ai.application.protocols.outbound.brd_addendum_protocols import (
    BrdAddendumStore,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import ChatStore
from solution_architect_ai.application.protocols.outbound.chat_title_protocols import ChatTitleStore
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionStore,
    ModelDataReader,
)
from solution_architect_ai.application.protocols.outbound.document_protocols import DocumentStore
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.application.services.requirement_refinement_service import (
    RequirementRefinementService,
)
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.application.services.task_conversation_services import (
    TaskConversationFactory,
    TaskConversationServices,
)
from solution_architect_ai.application.services.task_service import TaskAccess, TaskService
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.chat_titles import ChatTitleProvider
from solution_architect_ai.di.providers.diagrams import TaskModelDataReader
from solution_architect_ai.di.providers.discussions import DiscussionProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.infrastructure.workers.chat_title_worker import ChatTitleWorker
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.infrastructure.workers.task_workers import (
    TaskWorkers,
    TaskWorkersFactory,
    TaskWorkerSupervisor,
)
from solution_architect_ai.persistence.chat_title_store import SqlAlchemyChatTitleStore
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.discussions.store import SqlAlchemyDiscussionStore
from solution_architect_ai.persistence.documents.brd_addendum_store import (
    SqlAlchemyBrdAddendumStore,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.extractions.extraction_store import SqlAlchemyExtractionStore
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


@dataclass(frozen=True)
class SharedTaskRuntime:
    sessions: async_sessionmaker[AsyncSession]
    clients: LLMHttpClients
    capacity: GenerationCapacity
    runtime: GenerationRuntime
    checkpointer: AsyncPostgresSaver
    policy: ExtractionPolicy
    diagrams: TaskDiagramFactory


class BoundTaskProvider(Provider):
    scope: Scope = Scope.APP

    def __init__(self, shared: SharedTaskRuntime, actor: ActorContext) -> None:
        super().__init__()
        self.shared: SharedTaskRuntime = shared
        self.actor: ActorContext = actor

    @provide(override=True)
    def discussion_model_data(self) -> ModelDataReader | None:
        return TaskModelDataReader(self.shared.diagrams, self.actor.task_id)

    @provide(override=True)
    def database_sessions(self) -> async_sessionmaker[AsyncSession]:
        return self.shared.sessions

    @provide(override=True)
    def llm_http_clients(self) -> LLMHttpClients:
        return self.shared.clients

    @provide(override=True)
    def capacity(self) -> GenerationCapacity:
        return self.shared.capacity

    @provide(override=True)
    def generation_runtime(self) -> GenerationRuntime:
        return self.shared.runtime

    @provide(override=True)
    def actor_context(self) -> ActorContext:
        return self.actor

    @provide(override=True)
    def extraction_checkpointer(self) -> AsyncPostgresSaver:
        return self.shared.checkpointer

    @provide(override=True)
    def extraction_policy(self) -> ExtractionPolicy:
        return replace(self.shared.policy, task_id=self.actor.task_id)

    @provide(override=True)
    def chat_store(self) -> StoreContext[ChatStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyStore, task_id=self.actor.task_id)
        )

    @provide(override=True)
    def document_store(self) -> StoreContext[DocumentStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyDocumentStore, task_id=self.actor.task_id)
        )

    @provide(override=True)
    def addendum_store(self) -> StoreContext[BrdAddendumStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyBrdAddendumStore, actor=self.actor)
        )

    @provide(override=True)
    def extraction_store(self) -> StoreContext[ExtractionStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyExtractionStore, task_id=self.actor.task_id)
        )

    @provide(override=True)
    def clarification_store(self) -> StoreContext[ClarificationStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyClarificationStore, actor=self.actor)
        )

    @provide(override=True)
    def discussion_store(self) -> StoreContext[DiscussionStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyDiscussionStore, actor=self.actor)
        )

    @provide(override=True)
    def title_store(self) -> StoreContext[ChatTitleStore]:
        return SqlAlchemyStoreContext(
            self.shared.sessions, partial(SqlAlchemyChatTitleStore, task_id=self.actor.task_id)
        )


class ScopedConversationFactory:
    def __init__(
        self, shared: SharedTaskRuntime, settings: Settings, actor: ActorContext, tasks: TaskService
    ) -> None:
        self.shared: SharedTaskRuntime = shared
        self.settings: Settings = settings
        self.actor: ActorContext = actor
        self.tasks: TaskService = tasks
        self.containers: dict[UUID, AsyncContainer] = {}
        self.lock: asyncio.Lock = asyncio.Lock()

    async def _container(self, task_id: UUID, *, write: bool = False) -> AsyncContainer:
        await self.tasks.authorize(task_id, TaskAccess.WRITE if write else TaskAccess.READ)
        async with self.lock:
            if task_id not in self.containers:
                self.containers[task_id] = make_async_container(
                    AppProvider(),
                    DocumentProvider(),
                    ExtractionProvider(),
                    ChatTitleProvider(),
                    DiscussionProvider(),
                    BoundTaskProvider(self.shared, replace(self.actor, task_id=task_id)),
                    context={Settings: self.settings},
                )
            return self.containers[task_id]

    async def for_task(self, task_id: UUID, *, write: bool = False) -> TaskConversationServices:
        container: AsyncContainer = await self._container(task_id, write=write)
        return TaskConversationServices(
            await container.get(ChatService),
            await container.get(DocumentService),
            await container.get(RequirementsExtractionService),
            await container.get(ClarificationService),
            await container.get(DiscussionService),
            await container.get(BrdAddendumService),
            await container.get(ExtractionRetryService),
            await container.get(RequirementRefinementService),
            await container.get(AnswerReviewService),
            await container.get(RequirementBriefService),
        )

    async def workers_for_task(self, task_id: UUID) -> TaskWorkers:
        container: AsyncContainer = await self._container(task_id)
        return TaskWorkers(
            await container.get(RunWorker),
            await container.get(ExtractionWorker),
            await container.get(ChatTitleWorker),
            await container.get(DocumentService),
        )

    async def close(self) -> None:
        for container in self.containers.values():
            await container.close()


class TaskScopeProvider(Provider):
    scope: Scope = Scope.APP
    shared: CompositeDependencySource = provide(SharedTaskRuntime)
    supervisor: CompositeDependencySource = provide(TaskWorkerSupervisor)
    conversation_factory: CompositeDependencySource = alias(
        ScopedConversationFactory, provides=TaskConversationFactory
    )
    worker_factory: CompositeDependencySource = alias(
        ScopedConversationFactory, provides=TaskWorkersFactory
    )

    @provide
    async def factory(
        self, shared: SharedTaskRuntime, settings: Settings, actor: ActorContext, tasks: TaskService
    ) -> AsyncGenerator[ScopedConversationFactory]:
        factory: ScopedConversationFactory = ScopedConversationFactory(
            shared, settings, actor, tasks
        )
        try:
            yield factory
        finally:
            await factory.close()
