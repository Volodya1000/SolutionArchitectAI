from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    ProjectSummary,
    TaskBinding,
    TaskSummary,
)
from solution_architect_ai.application.models.outbound.task_models import ProjectScope, TaskIntent


class TaskStore(Protocol):
    async def list_projects(self, allowed_workspace_id: UUID) -> list[ProjectSummary]: ...

    async def list_tasks(
        self, project_id: UUID, allowed_workspace_id: UUID
    ) -> list[TaskSummary]: ...

    async def resolve_task(
        self, task_id: UUID, actor_id: UUID, allowed_workspace_id: UUID
    ) -> TaskBinding: ...

    async def resolve_project(
        self, project_id: UUID, allowed_workspace_id: UUID
    ) -> ProjectScope: ...

    async def prepare_task(
        self, command: CreateTask, scope: ProjectScope, *, base_main_sha: str | None = None
    ) -> TaskIntent: ...
    async def find_creation(
        self, command: CreateTask, scope: ProjectScope
    ) -> TaskBinding | None: ...
