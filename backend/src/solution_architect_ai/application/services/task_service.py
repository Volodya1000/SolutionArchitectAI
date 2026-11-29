from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.task_models import (
    CreateTask,
    ProjectScope,
    TaskBinding,
    TaskGitState,
    TaskIntent,
)
from solution_architect_ai.application.protocols.store_context_protocols import StoreContext
from solution_architect_ai.application.protocols.task_protocols import TaskStore


class TaskService:
    def __init__(
        self, store_context: StoreContext[TaskStore], actor: ActorContext, workspace_id: UUID
    ) -> None:
        self.store_context: StoreContext[TaskStore] = store_context
        self.actor: ActorContext = actor
        self.workspace_id: UUID = workspace_id

    async def authorize(self, task_id: UUID, *, write: bool = False) -> TaskBinding:
        store: TaskStore
        async with self.store_context.open() as store:
            binding: TaskBinding = await store.resolve_task(
                task_id, self.actor.id, self.workspace_id
            )
        if write and not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")
        if write and binding.git_state == TaskGitState.RECONCILIATION_REQUIRED:
            raise ArchitectureFailure(
                "reconciliation_required", "Reconcile this task before writing"
            )
        return binding

    async def prepare(self, project_id: UUID, command: CreateTask) -> TaskBinding:
        store: TaskStore
        async with self.store_context.open() as store:
            scope: ProjectScope = await store.resolve_project(project_id, self.workspace_id)
            if not self.actor.can_write:
                raise PermissionDenied("architecture_write_denied")
            intent: TaskIntent = await store.prepare_task(command, scope)
            return intent.binding
