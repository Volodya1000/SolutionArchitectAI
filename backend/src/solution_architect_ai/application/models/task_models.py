from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import StringConstraints

from solution_architect_ai.application.models.chat_dto import DTO, Text

type GitSha = Annotated[str, StringConstraints(pattern="^[0-9a-f]{40}$")]
type TaskBranchRef = Annotated[str, StringConstraints(pattern="^refs/heads/task/[0-9a-f-]{36}$")]


class TaskGitState(StrEnum):
    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    RECONCILIATION_REQUIRED = "reconciliation_required"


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
class TaskBinding:
    task_id: UUID
    project_id: UUID
    workspace_id: UUID
    repository_id: UUID
    branch_ref: TaskBranchRef | None
    base_main_sha: GitSha | None
    head_sha: GitSha | None
    git_state: TaskGitState


class CreateTask(DTO):
    operation_id: UUID
    title: Text


@dataclass(frozen=True)
class TaskIntent:
    binding: TaskBinding
    operation_id: UUID
    title: str


@dataclass(frozen=True)
class TaskArchitectureStatus:
    binding: TaskBinding
    observed_head: str | None
    published_draft_version: int | None
    published_head: str | None
    draft_version: int | None
    draft_base: str | None
    pending_operations: tuple[UUID, ...]
