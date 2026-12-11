from functools import partial
from uuid import UUID

from dishka import Provider, Scope, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.agents.sketch_generation_agent import (
    SketchGenerationAgent as StructuredSketchGenerationAgent,
)
from solution_architect_ai.application.internal.architecture.publication.publication_runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.sketches.sketch_runtime import (
    SketchRuntime,
)
from solution_architect_ai.application.internal.architecture.workspace.diagram_snapshot import (
    DiagramSnapshotReader,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.protocols.inbound.sketch_protocols import TaskSketchFactory
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.sketch_protocols import (
    SketchDiagramRenderer,
    SketchGenerationAgent,
)
from solution_architect_ai.application.protocols.outbound.sketch_store_protocols import SketchStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.sketch_service import SketchService
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.architecture import TaskContextResolver
from solution_architect_ai.infrastructure.rendering.sketch_diagram_generator import (
    SketchDiagramGenerator,
)
from solution_architect_ai.persistence.sketches import SqlAlchemySketchStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ScopedSketchFactory:
    def __init__(
        self,
        resolver: TaskContextResolver,
        codec: ArchitectureCodec,
        sessions: async_sessionmaker[AsyncSession],
        publication: PublicationRuntime,
        runtime: SketchRuntime,
    ) -> None:
        self._resolver: TaskContextResolver = resolver
        self._codec: ArchitectureCodec = codec
        self._sessions: async_sessionmaker[AsyncSession] = sessions
        self._publication: PublicationRuntime = publication
        self._runtime: SketchRuntime = runtime

    async def for_task(self, task_id: UUID, *, write: bool = False) -> SketchService:
        task: ArchitectureTaskContext = await self._resolver.resolve(
            task_id, TaskAccess.WRITE if write else TaskAccess.READ
        )
        context: StoreContext[SketchStore] = SqlAlchemyStoreContext(
            self._sessions, partial(SqlAlchemySketchStore, task_id=task.binding.task_id)
        )
        return SketchService(
            task,
            DiagramSnapshotReader(task, self._codec, self._publication.repository),
            self._publication.sources,
            context,
            self._runtime,
        )


class SketchProvider(Provider):
    sketch_runtime: CompositeDependencySource = provide(SketchRuntime, scope=Scope.APP)
    sketch_factory: CompositeDependencySource = provide(
        ScopedSketchFactory, provides=TaskSketchFactory, scope=Scope.APP
    )
    sketch_renderer: CompositeDependencySource = provide(
        SketchDiagramGenerator, provides=SketchDiagramRenderer, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    def sketch_agent(
        self, generator: StructuredOutputGenerator, settings: Settings
    ) -> SketchGenerationAgent:
        profile: LLMSettings = settings.llm
        return StructuredSketchGenerationAgent(
            generator,
            ModelProfile(
                profile.model,
                StructuredMode(profile.structured_mode),
                profile.context_window,
                profile.output_limit,
                profile.service_tokens,
            ),
            SketchGenerationPolicy(
                requests=profile.retry.max_total_requests,
                deadline=profile.retry.deadline_seconds,
                request_timeout=profile.retry.request_timeout_seconds,
                network_retries=profile.retry.network_retries,
                validation_retries=profile.retry.validation_retries,
            ),
        )
