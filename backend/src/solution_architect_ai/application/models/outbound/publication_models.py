from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationFailure,
    OperationOutcome,
    OperationStage,
    PublicationResult,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.git_models import (
    FrozenCommit,
    PublicationEvidence,
)
from solution_architect_ai.domain.immutability import require_immutable


class CommandKind(StrEnum):
    PUBLISH_DRAFT = "publish_draft"
    CREATE_TASK_BRANCH = "create_task_branch"
    ACCEPT_DRAFT_BASE = "accept_draft_base"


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

    def __post_init__(self) -> None:
        object.__setattr__(self, "command_kind", CommandKind(self.command_kind))
        if self.actor.task_id != self.binding.task_id:
            raise ValueError("Publication actor and binding must identify the same task")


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

    def __post_init__(self) -> None:
        object.__setattr__(self, "stage", OperationStage(self.stage))
        object.__setattr__(self, "outcome", OperationOutcome(self.outcome))
        object.__setattr__(self, "recovery_status", RecoveryStatus(self.recovery_status))
        require_immutable(self)
        self._validate_terminal()
        if self.error is not None and self.error.operation_id != self.intent.operation_id:
            raise ValueError("Operation error identity differs from intent")
        self._validate_recipe()

    def _validate_terminal(self) -> None:
        terminal: bool = self.stage == OperationStage.COMPLETED
        if terminal != (self.outcome != OperationOutcome.PENDING):
            raise ValueError("Completed operations require a terminal outcome")
        match self.outcome:
            case OperationOutcome.SUCCEEDED:
                self._validate_success()
            case OperationOutcome.CONFLICT | OperationOutcome.REJECTED:
                self._validate_failure()
            case OperationOutcome.PENDING:
                if self.error is not None or self.result is not None:
                    raise ValueError("Pending operations cannot contain a terminal result")

    def _validate_success(self) -> None:
        if self.result is None or self.error is not None or not self.inputs_ready:
            raise ValueError("Succeeded operations require ready inputs and a result without error")
        self._validate_result()

    def _validate_failure(self) -> None:
        if self.error is None or self.result is not None:
            raise ValueError("Failed operations require an error without a result")

    def _validate_recipe(self) -> None:
        if self.frozen is not None and (
            not self.inputs_ready
            or self.frozen.operation_id != self.intent.operation_id
            or self.frozen.expected_head != self.intent.expected_head
            or self.frozen.payload_digest != self.intent.payload_digest
        ):
            raise ValueError("Frozen recipe differs from operation intent")
        if (
            self.intent.command_kind == CommandKind.PUBLISH_DRAFT
            and (
                self.inputs_ready
                or self.stage in {OperationStage.GIT_PREPARED, OperationStage.GIT_PUBLISHED}
            )
            and self.frozen is None
        ):
            raise ValueError("Ready publication requires a frozen recipe")

    def _validate_result(self) -> None:
        match self.intent.command_kind:
            case CommandKind.CREATE_TASK_BRANCH:
                self._validate_initialization_result()
            case CommandKind.PUBLISH_DRAFT:
                self._validate_publication_result()
            case CommandKind.ACCEPT_DRAFT_BASE:
                self._validate_base_result()

    def _validate_initialization_result(self) -> None:
        binding: TaskBinding = self.intent.binding
        if not isinstance(self.result, TaskBinding):
            raise ValueError("Task initialization result differs from intent")
        if (
            self.result.task_id,
            self.result.project_id,
            self.result.workspace_id,
            self.result.repository_id,
            self.result.branch_ref,
        ) != (
            binding.task_id,
            binding.project_id,
            binding.workspace_id,
            binding.repository_id,
            binding.branch_ref,
        ):
            raise ValueError("Task initialization result differs from intent")
        if (
            self.result.git_state != TaskGitState.READY
            or self.result.base_main_sha != self.intent.expected_head
            or self.result.head_sha != self.intent.expected_head
        ):
            raise ValueError("Succeeded initialization requires the original READY binding")

    def _validate_publication_result(self) -> None:
        if not isinstance(self.result, PublicationResult) or self.frozen is None:
            raise ValueError("Publication requires its original result and frozen recipe")
        if (
            self.result.operation_id,
            self.result.task_id,
            self.result.draft_version,
            self.result.commit_sha,
            self.result.tree_sha,
            self.result.model_digest,
        ) != (
            self.intent.operation_id,
            self.intent.binding.task_id,
            self.intent.draft_version,
            self.frozen.planned_sha,
            self.frozen.tree_sha,
            self.frozen.model_digest,
        ):
            raise ValueError("Publication result differs from frozen recipe")

    def _validate_base_result(self) -> None:
        if not isinstance(self.result, DraftView) or self.intent.draft_version is None:
            raise ValueError("Base acceptance requires a draft result")
        if (self.result.task_id, self.result.version, self.result.base_head) != (
            self.intent.binding.task_id,
            self.intent.draft_version + 1,
            self.intent.expected_head,
        ):
            raise ValueError("Base acceptance result differs from intent")

    def validate_successor(self, successor: "ArchitectureOperation") -> None:
        if self.intent != successor.intent or (
            self.frozen is not None and self.frozen != successor.frozen
        ):
            raise ValueError("Operation intent and frozen recipe are immutable")
        stages: tuple[OperationStage, ...] = tuple(OperationStage)
        if stages.index(successor.stage) < stages.index(self.stage) or (
            self.inputs_ready and not successor.inputs_ready
        ):
            raise ValueError("Operation progress cannot move backwards")
        if self.stage == OperationStage.COMPLETED and (self.outcome, self.result, self.error) != (
            successor.outcome,
            successor.result,
            successor.error,
        ):
            raise ValueError("Terminal operation outcome is immutable")

    def freeze(self, recipe: FrozenCommit) -> "ArchitectureOperation":
        if self.stage != OperationStage.PREPARED or self.inputs_ready:
            raise ValueError("Only an unprepared recipe can be frozen")
        return replace(self, inputs_ready=True, frozen=recipe)

    def mark_git_prepared(self) -> "ArchitectureOperation":
        if (
            self.stage not in {OperationStage.PREPARED, OperationStage.GIT_PREPARED}
            or not self.inputs_ready
        ):
            raise ValueError("Git preparation requires frozen inputs")
        return replace(self, stage=OperationStage.GIT_PREPARED)

    def mark_published(self, evidence: PublicationEvidence) -> "ArchitectureOperation":
        if (
            self.stage == OperationStage.COMPLETED
            or not evidence.published
            or not self.inputs_ready
        ):
            raise ValueError("Publication requires proof and frozen inputs")
        return replace(self, stage=OperationStage.GIT_PUBLISHED, evidence=evidence)

    def succeed(
        self,
        result: PublicationResult | TaskBinding | DraftView,
        *,
        recovery_status: RecoveryStatus = RecoveryStatus.READY,
        diagnostic: str | None = None,
    ) -> "ArchitectureOperation":
        if self.stage == OperationStage.COMPLETED:
            raise ValueError("Completed operations cannot change outcome")
        return replace(
            self,
            stage=OperationStage.COMPLETED,
            outcome=OperationOutcome.SUCCEEDED,
            inputs_ready=True,
            result=result,
            recovery_status=recovery_status,
            diagnostic=diagnostic,
        )

    def reject(self, error: OperationFailure, *, conflict: bool = False) -> "ArchitectureOperation":
        if self.stage == OperationStage.COMPLETED:
            raise ValueError("Completed operations cannot change outcome")
        return replace(
            self,
            stage=OperationStage.COMPLETED,
            outcome=OperationOutcome.CONFLICT if conflict else OperationOutcome.REJECTED,
            error=error,
        )
