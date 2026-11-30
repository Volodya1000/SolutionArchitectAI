from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.models.inbound.task_models import TaskBinding


@dataclass(frozen=True)
class RepositoryScope:
    workspace_id: UUID
    repository_id: UUID


@dataclass(frozen=True)
class ProjectScope:
    project_id: UUID
    workspace_id: UUID
    repository_id: UUID


@dataclass(frozen=True)
class TaskIntent:
    binding: TaskBinding
    operation_id: UUID
    title: str
