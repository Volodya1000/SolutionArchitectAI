from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from pydantic import Field, field_validator

from solution_architect_ai.application.models.architecture_dto import ArchitectureDTO, DraftView
from solution_architect_ai.application.models.chat_dto import Text
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.git_models import FrozenCommit, PublicationEvidence
from solution_architect_ai.application.models.task_models import GitSha, TaskBinding
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue


class CommandKind(StrEnum):
    PUBLISH_DRAFT = "publish_draft"
    CREATE_TASK_BRANCH = "create_task_branch"
    ACCEPT_DRAFT_BASE = "accept_draft_base"


def request_digest(
    actor: ActorContext, binding: TaskBinding, kind: CommandKind, command_json: str
) -> str:
    return sha256(
        f"architecture-command-v1/{actor.id}/{binding.workspace_id}/{binding.task_id}/{binding.repository_id}/{kind}\n{command_json}".encode()
    ).hexdigest()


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


@dataclass(frozen=True)
# Durable command envelope is flat and versioned independently of mutable task state.
class PublicationIntent:  # pylint: disable=too-many-instance-attributes
    operation_id: UUID
    command_kind: CommandKind
    binding: TaskBinding
    actor: ActorContext
    request_digest: str
    payload_digest: str
    created_at: datetime
    draft_version: int | None
    expected_head: str
    selected_draft_digest: str | None
    command_json: str


@dataclass(frozen=True)
# Journal value owns a frozen recipe and the original terminal result.
class ArchitectureOperation:  # pylint: disable=too-many-instance-attributes
    intent: PublicationIntent
    stage: OperationStage
    outcome: OperationOutcome
    recovery_status: RecoveryStatus
    inputs_ready: bool
    frozen: FrozenCommit | None = None
    result: PublicationResult | TaskBinding | DraftView | None = None
    error: OperationFailure | None = None
    evidence: PublicationEvidence | None = None
    diagnostic: str | None = None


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


def operation_view(operation: ArchitectureOperation) -> OperationView:
    return OperationView(
        operation_id=operation.intent.operation_id,
        task_id=operation.intent.binding.task_id,
        draft_version=operation.intent.draft_version,
        expected_head=operation.intent.expected_head,
        stage=operation.stage,
        outcome=operation.outcome,
        recovery_status=operation.recovery_status,
        inputs_ready=operation.inputs_ready,
        planned_sha=operation.frozen.planned_sha if operation.frozen else None,
        result=operation.result,
        error=operation.error,
        diagnostic=operation.diagnostic,
        operation_url=f"/api/tasks/{operation.intent.binding.task_id}/architecture/operations/{operation.intent.operation_id}",
    )
