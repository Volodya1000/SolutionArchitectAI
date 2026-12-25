from dataclasses import dataclass
from enum import StrEnum
from re import fullmatch
from typing import Annotated
from uuid import UUID

from pydantic import StringConstraints

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.domain.task_branches import TASK_BRANCH_PATTERN, task_branch_owner

type GitSha = Annotated[str, StringConstraints(pattern="^[0-9a-f]{40}$")]


type TaskBranchRef = Annotated[str, StringConstraints(pattern=TASK_BRANCH_PATTERN)]


class TaskGitState(StrEnum):
    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    RECONCILIATION_REQUIRED = "reconciliation_required"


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

    def __post_init__(self) -> None:
        object.__setattr__(self, "git_state", TaskGitState(self.git_state))
        if self.branch_ref is not None and task_branch_owner(self.branch_ref) != self.task_id:
            raise ValueError("Git branch must belong to the task")
        for sha in (self.base_main_sha, self.head_sha):
            if sha is not None and fullmatch(r"[0-9a-f]{40}", sha) is None:
                raise ValueError("Git SHA must be a 40 character hex value")
        if self.git_state == TaskGitState.READY:
            _git: ReadyGitBinding = self.ready_git

    @property
    def ready_git(self) -> "ReadyGitBinding":
        if (
            self.git_state != TaskGitState.READY
            or self.branch_ref is None
            or self.base_main_sha is None
            or self.head_sha is None
        ):
            raise ValueError("READY requires a complete Git binding")
        return ReadyGitBinding(self.branch_ref, self.base_main_sha, self.head_sha)


@dataclass(frozen=True)
class ReadyGitBinding:
    branch_ref: str
    base_main_sha: str
    head_sha: str

    def __post_init__(self) -> None:
        if task_branch_owner(self.branch_ref) is None or any(
            fullmatch(r"[0-9a-f]{40}", sha) is None for sha in (self.base_main_sha, self.head_sha)
        ):
            raise ValueError("Invalid ready Git binding")


class CreateTask(DTO):
    operation_id: UUID
    title: Text


@dataclass(frozen=True)
class TaskArchitectureStatus:
    binding: TaskBinding
    observed_head: str | None
    published_draft_version: int | None
    published_head: str | None
    draft_version: int | None
    draft_base: str | None
    pending_operations: tuple[UUID, ...]
    planned_branch_ref: TaskBranchRef | None = None


@dataclass(frozen=True)
class ProjectSummary:
    project_id: UUID
    workspace_id: UUID
    title: str
    can_create_tasks: bool = False
    setup_error: str | None = None


@dataclass(frozen=True)
class TaskSummary:
    binding: TaskBinding
    title: str
