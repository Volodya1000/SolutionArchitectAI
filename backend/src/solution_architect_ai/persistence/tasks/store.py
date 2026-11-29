from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.task_models import (
    CreateTask,
    ProjectScope,
    TaskBinding,
    TaskGitState,
    TaskIntent,
)
from solution_architect_ai.persistence.models import ProjectRow, TaskRow, WorkspaceRepositoryRow


def task_binding(task: TaskRow, scope: ProjectScope) -> TaskBinding:
    return TaskBinding(
        task.id,
        task.project_id,
        scope.workspace_id,
        scope.repository_id,
        task.branch_ref,
        task.base_main_sha,
        task.head_sha,
        TaskGitState(task.git_state),
    )


class SqlAlchemyTaskStore:
    def __init__(self, session: AsyncSession, *, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def resolve_project(self, project_id: UUID, allowed_workspace_id: UUID) -> ProjectScope:
        repository_id: UUID | None = await self.session.scalar(
            select(WorkspaceRepositoryRow.repository_id)
            .join(ProjectRow, ProjectRow.workspace_id == WorkspaceRepositoryRow.workspace_id)
            .where(ProjectRow.id == project_id, ProjectRow.workspace_id == allowed_workspace_id)
        )
        if repository_id is None:
            raise Missing("project")
        return ProjectScope(project_id, allowed_workspace_id, repository_id)

    async def resolve_task(
        self, task_id: UUID, actor_id: UUID, allowed_workspace_id: UUID
    ) -> TaskBinding:
        # The caller resolves allowed_workspace_id from server configuration, never model JSON.
        if actor_id != self.actor.id:
            raise Missing("task")
        task: TaskRow | None = await self.session.get(TaskRow, task_id)
        if task is None:
            raise Missing("task")
        try:
            scope: ProjectScope = await self.resolve_project(task.project_id, allowed_workspace_id)
        except Missing:
            raise Missing("task") from None
        if task.repository_id != scope.repository_id:
            raise Missing("task")
        return task_binding(task, scope)

    async def prepare_task(self, command: CreateTask, scope: ProjectScope) -> TaskIntent:
        # Workspace lock serializes duplicate intents across its projects, including first inserts.
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == scope.workspace_id)
            .with_for_update()
        )
        existing: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(
                TaskRow.creation_operation_id == command.operation_id,
                TaskRow.creation_workspace_id == scope.workspace_id,
            )
        )
        if existing is not None:
            if existing.project_id != scope.project_id or existing.title != command.title:
                raise ArchitectureFailure("operation_payload_conflict", "Task intent differs")
            return TaskIntent(task_binding(existing, scope), command.operation_id, command.title)
        task_id: UUID = uuid4()
        task: TaskRow = TaskRow(
            id=task_id,
            project_id=scope.project_id,
            title=command.title,
            repository_id=scope.repository_id,
            branch_ref=f"refs/heads/task/{task_id}",
            git_state=TaskGitState.INITIALIZING.value,
            creation_workspace_id=scope.workspace_id,
            creation_operation_id=command.operation_id,
        )
        self.session.add(task)
        await self.session.flush()
        return TaskIntent(task_binding(task, scope), command.operation_id, command.title)
