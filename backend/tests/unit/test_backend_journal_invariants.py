from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.proposals import proposal_record as make_proposal
from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationOutcome,
    OperationStage,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.architecture.operation_store import operation_value
from solution_architect_ai.persistence.proposals.mapping import proposal_record
from solution_architect_ai.persistence.proposals.models import ProposalRow


def prepared_operation() -> ArchitectureOperation:
    binding: TaskBinding = TaskBinding(
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
        UUID(int=4),
        f"refs/heads/task/{UUID(int=1)}",
        "a" * 40,
        "b" * 40,
        TaskGitState.READY,
    )
    intent: PublicationIntent = PublicationIntent(
        UUID(int=5),
        CommandKind.PUBLISH_DRAFT,
        binding,
        ActorContext.local(binding.task_id),
        "c" * 64,
        "d" * 64,
        datetime(2026, 12, 1, tzinfo=UTC),
        1,
        "b" * 40,
        "e" * 64,
        "{}",
    )
    return ArchitectureOperation(
        intent, OperationStage.PREPARED, OperationOutcome.PENDING, RecoveryStatus.READY, False
    )


def test_completed_journal_requires_a_terminal_outcome() -> None:
    with pytest.raises(ValueError, match="terminal outcome"):
        replace(prepared_operation(), stage=OperationStage.COMPLETED)


def test_completed_pending_cannot_be_restored_from_journal() -> None:
    operation: ArchitectureOperation = prepared_operation()
    payload: str = (
        TypeAdapter(ArchitectureOperation)
        .dump_json(operation)
        .decode()
        .replace('"stage":"prepared"', '"stage":"completed"')
    )
    intent: PublicationIntent = operation.intent
    row: ArchitectureOperationRow = ArchitectureOperationRow(
        workspace_id=intent.binding.workspace_id,
        operation_id=intent.operation_id,
        task_id=intent.binding.task_id,
        repository_id=intent.binding.repository_id,
        branch_ref=intent.binding.branch_ref,
        command_kind=intent.command_kind,
        request_digest=intent.request_digest,
        payload_digest=intent.payload_digest,
        intent_json=TypeAdapter(PublicationIntent).dump_json(intent).decode(),
        selected_draft_digest=intent.selected_draft_digest,
        draft_version=1,
        inputs_ready=False,
        stage="completed",
        outcome="pending",
        recovery_status="ready",
        value_json=payload,
        created_at=intent.created_at,
    )
    with pytest.raises(StoredDataCorrupt, match="architecture_operation_corrupt"):
        operation_value(row)


@pytest.mark.parametrize("field", ["state", "id", "task_id", "chat_id", "parent_id"])
def test_proposal_hydration_rejects_sql_json_disagreement(field: str) -> None:
    record: ProposalRecord = make_proposal(UUID(int=1), task_id=UUID(int=2))
    row: ProposalRow = ProposalRow(
        id=record.view.proposal_id,
        workspace_id=UUID(int=3),
        task_id=record.view.task_id,
        chat_id=record.view.chat_id,
        parent_id=None,
        command_json=record.command.model_dump_json(),
        base_json=record.base_json,
        pins_json=record.pins_json,
        context_json=record.context_json,
        profile_json=record.profile_json,
        deadline=record.deadline,
        view_json=record.view.model_dump_json(),
        state=record.view.status,
    )
    setattr(row, field, "cancelled" if field == "state" else UUID(int=99))

    with pytest.raises(StoredDataCorrupt, match="proposal"):
        proposal_record(row)
