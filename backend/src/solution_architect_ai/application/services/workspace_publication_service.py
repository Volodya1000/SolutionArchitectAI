from collections.abc import Awaitable, Callable
from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.publication.provisioning import (
    provision_repository,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    ProjectSummary,
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.models.outbound.task_models import (
    ProjectScope,
    RepositoryScope,
    TaskIntent,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)


class WorkspacePublicationService:
    def __init__(
        self,
        context: StoreContext[ArchitecturePublicationStore],
        task_store: StoreContext[TaskStore],
        actor: ActorContext,
        workspace_id: UUID,
        runtime: PublicationRuntime,
        publication_for_task: Callable[[UUID], Awaitable[ArchitecturePublicationService]],
    ) -> None:
        self._context: StoreContext[ArchitecturePublicationStore] = context
        self._task_store: StoreContext[TaskStore] = task_store
        self._actor: ActorContext = actor
        self._workspace_id: UUID = workspace_id
        self._runtime: PublicationRuntime = runtime
        self._repository: ArchitectureRepository = runtime.repository
        self._lock: RepositoryLock = runtime.lock
        self._publication_for_task: Callable[[UUID], Awaitable[ArchitecturePublicationService]] = (
            publication_for_task
        )
        self._preparation_errors: dict[UUID, str] = {}

    async def create_task(self, project_id: UUID, command: CreateTask) -> TaskBinding:
        await self.provision_project(project_id)
        binding: TaskBinding = await self._prepare_task(project_id, command)
        publication: ArchitecturePublicationService = await self._publication_for_task(
            binding.task_id
        )
        return await publication.initialize(command.operation_id, command)

    async def provision_project(self, project_id: UUID) -> str:
        project: ProjectScope = await self._project_scope(project_id)
        scope: RepositoryScope = RepositoryScope(project.workspace_id, project.repository_id)
        head: str = await provision_repository(self._context, self._runtime, scope)
        self._preparation_errors.pop(project_id, None)
        return head

    async def list_projects(self) -> list[ProjectSummary]:
        store: TaskStore
        async with self._task_store.open() as store:
            projects: list[ProjectSummary] = await store.list_projects(self._workspace_id)
        return [await self._get_project_status(project) for project in projects]

    async def _get_project_status(self, project: ProjectSummary) -> ProjectSummary:
        if not project.can_create_tasks:
            return replace(project, setup_error=self._preparation_errors.get(project.project_id))
        try:
            scope: ProjectScope = await self._project_scope(project.project_id)
            await self._repository.read_head(
                RepositoryScope(scope.workspace_id, scope.repository_id), "refs/heads/main"
            )
        except ArchitectureFailure as error:
            return replace(project, can_create_tasks=False, setup_error=error.code)
        except (OSError, TimeoutError):
            return replace(project, can_create_tasks=False, setup_error="storage_unavailable")
        return project

    async def prepare_projects(self) -> None:
        if not self._actor.can_write:
            return
        store: TaskStore
        async with self._task_store.open() as store:
            projects: list[ProjectSummary] = await store.list_projects(self._workspace_id)
        project: ProjectSummary
        for project in projects:
            try:
                await self.provision_project(project.project_id)
            except ArchitectureFailure as error:
                self._preparation_errors[project.project_id] = error.code
            except (OSError, TimeoutError):
                self._preparation_errors[project.project_id] = "storage_unavailable"

    async def _prepare_task(self, project_id: UUID, command: CreateTask) -> TaskBinding:
        scope: ProjectScope = await self._project_scope(project_id)
        store: TaskStore
        async with self._task_store.open() as store:
            existing: TaskBinding | None = await store.find_creation(command, scope)
        if existing is not None:
            return existing
        async with self._lock.acquire(scope.repository_id):
            base: str = await self._repository.read_head(
                RepositoryScope(scope.workspace_id, scope.repository_id), "refs/heads/main"
            )
            async with self._task_store.open() as store:
                scope = await store.resolve_project(project_id, self._workspace_id)
                intent: TaskIntent = await store.prepare_task(command, scope, base_main_sha=base)
                return intent.binding

    async def pending_publications(self) -> tuple[ArchitectureOperation, ...]:
        store: ArchitecturePublicationStore
        async with self._context.open() as store:
            return await store.publication.pending_operations(self._workspace_id)

    async def _project_scope(self, project_id: UUID) -> ProjectScope:
        store: TaskStore
        async with self._task_store.open() as store:
            scope: ProjectScope = await store.resolve_project(project_id, self._workspace_id)
        ensure_can_write(self._actor)
        return scope
