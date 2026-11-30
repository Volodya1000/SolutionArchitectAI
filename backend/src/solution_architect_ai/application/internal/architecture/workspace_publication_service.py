from uuid import UUID

from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.inbound.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.models.outbound.task_models import (
    ProjectScope,
    RepositoryScope,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class WorkspacePublicationService:
    def __init__(
        self,
        context: StoreContext[ArchitectureStore],
        task_service: TaskService,
        repository: ArchitectureRepository,
        lock: RepositoryLock,
    ) -> None:
        self.context: StoreContext[ArchitectureStore] = context
        self.task_service: TaskService = task_service
        self.repository: ArchitectureRepository = repository
        self.lock: RepositoryLock = lock

    async def provision_project(self, project_id: UUID) -> str:
        project: ProjectScope = await self._project_scope(project_id)
        scope: RepositoryScope = RepositoryScope(project.workspace_id, project.repository_id)
        store: ArchitectureStore
        async with self.context.open() as store:
            ready: bool = await store.publication.repository_is_ready(scope.workspace_id)
        head: str = (
            await self.repository.read_head(scope, "refs/heads/main")
            if ready
            else await self.repository.provision(
                scope, ArchitectureModel(scope.workspace_id, "Workspace architecture")
            )
        )
        async with self.context.open() as store:
            await store.publication.mark_repository_ready(scope.workspace_id)
        return head

    async def prepare_task(self, project_id: UUID, command: CreateTask) -> TaskBinding:
        scope: ProjectScope = await self._project_scope(project_id)
        existing: TaskBinding | None = await self._find_creation(command, scope)
        if existing is not None:
            return existing
        async with self.lock.acquire(scope.repository_id):
            base: str = await self.repository.read_head(
                RepositoryScope(scope.workspace_id, scope.repository_id), "refs/heads/main"
            )
            return await self.task_service.prepare(project_id, command, base_main_sha=base)

    async def pending_publications(self) -> tuple[ArchitectureOperation, ...]:
        store: ArchitectureStore
        async with self.context.open() as store:
            return await store.publication.pending_operations(self.task_service.workspace_id)

    async def _project_scope(self, project_id: UUID) -> ProjectScope:
        store: TaskStore
        async with self.task_service.store_context.open() as store:
            scope: ProjectScope = await store.resolve_project(
                project_id, self.task_service.workspace_id
            )
        if not self.task_service.actor.can_write:
            raise PermissionDenied("architecture_write_denied")
        return scope

    async def _find_creation(self, command: CreateTask, scope: ProjectScope) -> TaskBinding | None:
        store: TaskStore
        async with self.task_service.store_context.open() as store:
            return await store.find_creation(command, scope)
