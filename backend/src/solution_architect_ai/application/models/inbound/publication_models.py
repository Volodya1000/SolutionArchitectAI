from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from solution_architect_ai.application.models.inbound.architecture_dto import (
    ArchitectureDTO,
    DraftView,
)
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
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


class SelectedDraftPublication(ArchitectureDTO):
    expected_current_version: Annotated[int, Field(ge=1)]
    selected_draft_digest: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    reviewed_diff_digest: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class DraftPublicationReview(ArchitectureDTO):
    task_id: UUID
    draft_version: int
    draft_base: GitSha | None
    draft_digest: str
    current_draft_version: int
    current_draft_base: GitSha | None
    current_draft_digest: str
    expected_head: GitSha
    head_model_digest: str
    diff: ModelDiff
    requires_base_review: bool
    reviewed_diff_digest: str


class PublishDraft(ArchitectureDTO):
    operation_id: UUID
    draft_version: Annotated[int, Field(ge=1)]
    expected_head: GitSha
    reason: Text
    selection: SelectedDraftPublication | None = None

    @field_validator("reason")
    @classmethod
    def reason_without_nul(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("Reason must not contain U+0000")
        return value


class InitializeArchitecture(ArchitectureDTO):
    operation_id: UUID


class PublicationResult(ImmutableDTO):
    operation_id: UUID
    task_id: UUID
    draft_version: int
    commit_sha: GitSha
    tree_sha: GitSha
    model_digest: str

    @model_validator(mode="after")
    def validate_result(self) -> "PublicationResult":
        if (
            self.draft_version < 1
            or len(self.model_digest) != 64
            or any(char not in "0123456789abcdef" for char in self.model_digest)
        ):
            raise ValueError("Publication requires a positive draft version and SHA-256 digest")
        return self


class OperationFailure(ImmutableDTO):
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
