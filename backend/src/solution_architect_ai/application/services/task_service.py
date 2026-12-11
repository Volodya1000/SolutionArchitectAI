from enum import Enum
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.models.inbound.task_models import (
    ProjectSummary,
    TaskBinding,
    TaskGitState,
    TaskSummary,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore


class TaskAccess(Enum):
    READ = "read"
    WRITE = "write"
    DRAFT_WRITE = "draft_write"


class TaskService:
    def __init__(
        self, store_context: StoreContext[TaskStore], actor: ActorContext, workspace_id: UUID
    ) -> None:
        self._store_context: StoreContext[TaskStore] = store_context
        self._actor: ActorContext = actor
        self._workspace_id: UUID = workspace_id

    async def list_projects(self) -> list[ProjectSummary]:
        store: TaskStore
        async with self._store_context.open() as store:
            return await store.list_projects(self._workspace_id)

    async def list_tasks(self, project_id: UUID) -> list[TaskSummary]:
        store: TaskStore
        async with self._store_context.open() as store:
            return await store.list_tasks(project_id, self._workspace_id)

    async def authorize(self, task_id: UUID, access: TaskAccess = TaskAccess.READ) -> TaskBinding:
        store: TaskStore
        async with self._store_context.open() as store:
            binding: TaskBinding = await store.resolve_task(
                task_id, self._actor.id, self._workspace_id
            )
        if access is not TaskAccess.READ:
            ensure_can_write(self._actor)
        if (
            access is TaskAccess.DRAFT_WRITE
            and binding.git_state == TaskGitState.RECONCILIATION_REQUIRED
        ):
            raise ArchitectureFailure(
                "reconciliation_required", "Reconcile this task before writing"
            )
        return binding

    async def authorize_recovery(self, stored: TaskBinding) -> TaskBinding:
        binding: TaskBinding = await self.authorize(stored.task_id)
        if (binding.workspace_id, binding.repository_id, binding.branch_ref) != (
            stored.workspace_id,
            stored.repository_id,
            stored.branch_ref,
        ):
            raise ValueError("Stored operation scope does not match task")
        return binding
