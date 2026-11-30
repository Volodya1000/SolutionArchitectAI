from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, field_validator

from solution_architect_ai.application.models.inbound.architecture_dto import (
    ArchitectureDTO,
    DraftView,
)
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.task_models import GitSha, TaskBinding
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue


class OperationStage(StrEnum):
    PREPARED = "prepared"
    GIT_PREPARED = "git_prepared"
    GIT_PUBLISHED = "git_published"
    COMPLETED = "completed"


class OperationOutcome(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    CONFLICT = "conflict"
    REJECTED = "rejected"


class RecoveryStatus(StrEnum):
    READY = "ready"
    RETRYABLE = "retryable"
    RECONCILIATION_REQUIRED = "reconciliation_required"


class PublishDraft(ArchitectureDTO):
    operation_id: UUID
    draft_version: Annotated[int, Field(ge=1)]
    expected_head: GitSha
    reason: Text

    @field_validator("reason")
    @classmethod
    def reason_without_nul(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Reason must not contain U+0000")
        return value


class InitializeArchitecture(ArchitectureDTO):
    operation_id: UUID


class PublicationResult(ArchitectureDTO):
    operation_id: UUID
    task_id: UUID
    draft_version: int
    commit_sha: GitSha
    tree_sha: GitSha
    model_digest: str


class OperationFailure(ArchitectureDTO):
    operation_id: UUID
    status_code: int
    code: str
    message: str
    issues: tuple[ValidationIssue, ...] = ()


class OperationView(ArchitectureDTO):
    operation_id: UUID
    task_id: UUID
    draft_version: int | None
    expected_head: str
    stage: OperationStage
    outcome: OperationOutcome
    recovery_status: RecoveryStatus
    inputs_ready: bool
    planned_sha: str | None
    result: PublicationResult | TaskBinding | DraftView | None
    error: OperationFailure | None
    diagnostic: str | None
    operation_url: str
