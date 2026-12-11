from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Result, ScalarResult, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    request_digest,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    ProjectSummary,
    TaskBinding,
    TaskGitState,
    TaskSummary,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.application.models.outbound.task_models import ProjectScope, TaskIntent
from solution_architect_ai.persistence.architecture.models import AnalysisImportRow
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.architecture.operation_store import (
    SqlAlchemyPublicationStore,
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

    async def list_projects(self, allowed_workspace_id: UUID) -> list[ProjectSummary]:
        rows: Result[ProjectRow, str] = await self.session.execute(
            select(ProjectRow, WorkspaceRepositoryRow.provisioning_state)
            .join(
                WorkspaceRepositoryRow,
                WorkspaceRepositoryRow.workspace_id == ProjectRow.workspace_id,
            )
            .where(ProjectRow.workspace_id == allowed_workspace_id)
            .order_by(ProjectRow.title, ProjectRow.id)
        )
        return [
            ProjectSummary(
                row.id, row.workspace_id, row.title, self.actor.can_write and state == "ready"
            )
            for row, state in rows
        ]

    async def list_tasks(self, project_id: UUID, allowed_workspace_id: UUID) -> list[TaskSummary]:
        scope: ProjectScope = await self.resolve_project(project_id, allowed_workspace_id)
        rows: ScalarResult[TaskRow] = await self.session.scalars(
            select(TaskRow)
            .where(
                TaskRow.project_id == project_id,
                TaskRow.repository_id == scope.repository_id,
            )
            .order_by(TaskRow.title, TaskRow.id)
        )
        return [TaskSummary(task_binding(row, scope), row.title) for row in rows]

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

    async def find_creation(self, command: CreateTask, scope: ProjectScope) -> TaskBinding | None:
        existing: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(
                TaskRow.creation_operation_id == command.operation_id,
                TaskRow.creation_workspace_id == scope.workspace_id,
            )
        )
        if existing is None:
            return None
        if existing.project_id != scope.project_id or existing.title != command.title:
            raise ArchitectureFailure("operation_payload_conflict", "Task intent differs")
        return task_binding(existing, scope)

    async def prepare_task(
        self, command: CreateTask, scope: ProjectScope, *, base_main_sha: str | None = None
    ) -> TaskIntent:
        # Workspace lock serializes duplicate intents across its projects, including first inserts.
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == scope.workspace_id)
            .with_for_update()
        )
        existing: TaskBinding | None = await self.find_creation(command, scope)
        if existing is not None:
            return TaskIntent(existing, command.operation_id, command.title)
        if (
            await self.session.get(
                ArchitectureOperationRow, (scope.workspace_id, command.operation_id)
            )
            is not None
        ):
            raise ArchitectureFailure(
                "operation_payload_conflict", "Operation key belongs to another command"
            )
        if (
            await self.session.get(AnalysisImportRow, (scope.workspace_id, command.operation_id))
            is not None
        ):
            raise ArchitectureFailure(
                "operation_payload_conflict", "Operation key belongs to an analysis import"
            )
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
        if base_main_sha is not None:
            await self.prepare_initialization(task_binding(task, scope), command, base_main_sha)
        return TaskIntent(task_binding(task, scope), command.operation_id, command.title)

    async def prepare_initialization(
        self, binding: TaskBinding, command: CreateTask, base: str
    ) -> None:
        actor: ActorContext = replace(self.actor, task_id=binding.task_id)
        digest: str = request_digest(
            actor, binding, CommandKind.CREATE_TASK_BRANCH, command.model_dump_json()
        )
        await SqlAlchemyPublicationStore(self.session, actor).prepare_operation(
            PublicationIntent(
                command.operation_id,
                CommandKind.CREATE_TASK_BRANCH,
                binding,
                actor,
                digest,
                digest,
                datetime.now(UTC),
                None,
                base,
                None,
                command.model_dump_json(),
            )
        )
