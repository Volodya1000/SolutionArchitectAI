from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.task_models import ProjectScope, TaskIntent
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore


class TaskService:
    async def create(
        self,
        project_id: UUID,
        command: CreateTask,
        publications: TaskArchitecturePublicationFactory,
    ) -> TaskBinding:
        return await publications.create_task(project_id, command)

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

    async def authorize_recovery(self, stored: TaskBinding) -> TaskBinding:
        binding: TaskBinding = await self.authorize(stored.task_id)
        if (binding.workspace_id, binding.repository_id, binding.branch_ref) != (
            stored.workspace_id,
            stored.repository_id,
            stored.branch_ref,
        ):
            raise ValueError("Stored operation scope does not match task")
        return binding

    async def prepare(
        self, project_id: UUID, command: CreateTask, *, base_main_sha: str | None = None
    ) -> TaskBinding:
        store: TaskStore
        async with self.store_context.open() as store:
            scope: ProjectScope = await store.resolve_project(project_id, self.workspace_id)
            if not self.actor.can_write:
                raise PermissionDenied("architecture_write_denied")
            intent: TaskIntent = await store.prepare_task(
                command, scope, base_main_sha=base_main_sha
            )
            return intent.binding

    async def project_scope(self, project_id: UUID) -> ProjectScope:
        store: TaskStore
        async with self.store_context.open() as store:
            scope: ProjectScope = await store.resolve_project(project_id, self.workspace_id)
        if not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")
        return scope

    async def find_creation(self, command: CreateTask, scope: ProjectScope) -> TaskBinding | None:
        store: TaskStore
        async with self.store_context.open() as store:
            return await store.find_creation(command, scope)
