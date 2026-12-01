import asyncio
from collections.abc import AsyncGenerator
from functools import partial
from uuid import UUID

from dishka import Provider, Scope, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalPreflight,
)
from solution_architect_ai.application.internal.architecture.proposal_runtime import ProposalRuntime
from solution_architect_ai.application.internal.architecture.publication_runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.protocols.inbound.proposal_protocols import (
    TaskProposalFactory,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import (
    ProposalExecutor,
    ProposalStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.proposal_service import ProposalService
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.architecture import TaskContextResolver
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.concurrency.proposal_executor import (
    AsyncioProposalExecutor,
)
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


async def expire_proposals(context: StoreContext[ProposalStore]) -> None:
    store: ProposalStore
    async with context.open() as store:
        await store.recover(expired_only=True)


class ScopedProposalFactory:
    def __init__(
        self,
        resolver: TaskContextResolver,
        sessions: async_sessionmaker[AsyncSession],
        runtime: ProposalRuntime,
        codec: ArchitectureCodec,
        publication: PublicationRuntime,
    ) -> None:
        self._resolver: TaskContextResolver = resolver
        self._sessions: async_sessionmaker[AsyncSession] = sessions
        self._runtime: ProposalRuntime = runtime
        self._codec: ArchitectureCodec = codec
        self._publication: PublicationRuntime = publication

    async def for_task(self, task_id: UUID, *, write: bool = False) -> ProposalService:
        task: ArchitectureTaskContext = await self._resolver.resolve(
            task_id, TaskAccess.WRITE if write else TaskAccess.READ
        )
        context: StoreContext[ProposalStore] = SqlAlchemyStoreContext(
            self._sessions,
            partial(
                SqlAlchemyProposalStore, actor=task.actor, workspace_id=task.binding.workspace_id
            ),
        )
        preflight: ProposalPreflight = ProposalPreflight(
            task, self._codec, self._publication.repository, self._publication.sources
        )
        return ProposalService(
            context, preflight, self._runtime, task, self._codec, self._publication.lock
        )


class ProposalProvider(Provider):
    proposal_factory: CompositeDependencySource = provide(
        ScopedProposalFactory, provides=TaskProposalFactory, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    async def proposal_executor(
        self,
        database_sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
        actor: ActorContext,
    ) -> AsyncGenerator[ProposalExecutor]:
        executor: AsyncioProposalExecutor = AsyncioProposalExecutor()
        if settings.local_actor.workspace_id is None:
            raise ValueError("Proposals require a configured server Workspace")
        context: StoreContext[ProposalStore] = SqlAlchemyStoreContext(
            database_sessions,
            partial(
                SqlAlchemyProposalStore, actor=actor, workspace_id=settings.local_actor.workspace_id
            ),
        )
        async with context.open() as store:
            await store.recover()
        expiry: asyncio.Task[None] = asyncio.create_task(
            executor.watch_expiry(partial(expire_proposals, context))
        )
        try:
            yield executor
        finally:
            expiry.cancel()
            await asyncio.gather(expiry, return_exceptions=True)
            await executor.stop()

    @provide(scope=Scope.APP)
    def proposal_runtime(
        self,
        generator: StructuredOutputGenerator,
        executor: ProposalExecutor,
        capacity: GenerationCapacity,
        execution: TechnicalExecution,
        settings: Settings,
    ) -> ProposalRuntime:
        profile: LLMSettings = settings.llm
        return ProposalRuntime(
            ArchitectureDesignAgent(generator),
            ModelProfile(
                profile.model,
                StructuredMode(profile.structured_mode),
                profile.context_window,
                profile.output_limit,
                profile.service_tokens,
            ),
            profile.model_dump_json(exclude={"api_key"}),
            executor,
            capacity,
            execution,
            profile.retry.deadline_seconds,
            profile.retry.request_timeout_seconds,
            profile.retry.max_total_requests,
            profile.retry.network_retries,
            profile.retry.validation_retries,
        )
