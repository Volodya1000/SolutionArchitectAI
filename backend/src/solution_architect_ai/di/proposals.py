from collections.abc import AsyncGenerator
from dataclasses import replace
from functools import partial
from uuid import UUID

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalPreflight,
)
from solution_architect_ai.application.internal.architecture.proposal_runtime import ProposalRuntime
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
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
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.proposal_service import ProposalService
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.architecture import ScopedArchitectureFactory
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.concurrency.proposal_executor import (
    AsyncioProposalExecutor,
)
from solution_architect_ai.persistence.proposals import SqlAlchemyProposalStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ScopedProposalFactory:
    def __init__(
        self,
        architecture: ScopedArchitectureFactory,
        sessions: async_sessionmaker[AsyncSession],
        runtime: ProposalRuntime,
    ) -> None:
        self.architecture: ScopedArchitectureFactory = architecture
        self.sessions: async_sessionmaker[AsyncSession] = sessions
        self.runtime: ProposalRuntime = runtime

    async def for_task(self, task_id: UUID, *, write: bool = False) -> ProposalService:
        await self.architecture.task_service.authorize(task_id)
        if write:
            ensure_can_write(self.architecture.actor)
        history: ArchitectureHistoryService = await self.architecture.history_for_task(task_id)
        context: StoreContext[ProposalStore] = SqlAlchemyStoreContext(
            self.sessions,
            partial(
                SqlAlchemyProposalStore,
                actor=replace(self.architecture.actor, task_id=task_id),
                workspace_id=history.binding.workspace_id,
            ),
        )
        return ProposalService(context, ProposalPreflight(history), self.runtime)


class ProposalProvider(Provider):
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
        try:
            yield executor
        finally:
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

    @provide(scope=Scope.APP)
    def proposal_factory(
        self,
        architecture: ScopedArchitectureFactory,
        sessions: async_sessionmaker[AsyncSession],
        runtime: ProposalRuntime,
    ) -> TaskProposalFactory:
        return ScopedProposalFactory(architecture, sessions, runtime)
