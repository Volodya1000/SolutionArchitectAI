from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
)
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationFailure,
    OperationOutcome,
    OperationStage,
    PublicationResult,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.git_models import (
    FrozenCommit,
    PublicationEvidence,
)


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
