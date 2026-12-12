from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.proposals import proposal_record as make_proposal
from backend.test_helpers.proposals import ready_record
from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAcceptanceReceipt,
    ProposalDecisionAudit,
    ProposalStatus,
    ProposalView,
)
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
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.proposals.mapping import proposal_record, write_view
from solution_architect_ai.persistence.proposals.models import ProposalRow
from solution_architect_ai.persistence.tasks.binding_mapping import read_task_binding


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


def journal_row(operation: ArchitectureOperation) -> ArchitectureOperationRow:
    intent: PublicationIntent = operation.intent
    return ArchitectureOperationRow(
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
        stage=operation.stage,
        outcome="pending",
        recovery_status="ready",
        value_json=TypeAdapter(ArchitectureOperation).dump_json(operation).decode(),
        created_at=intent.created_at,
    )


def test_completed_pending_cannot_be_restored_from_journal() -> None:
    row: ArchitectureOperationRow = journal_row(prepared_operation())
    row.stage = "completed"
    row.value_json = row.value_json.replace('"stage":"prepared"', '"stage":"completed"')
    with pytest.raises(StoredDataCorrupt, match="architecture_operation_corrupt"):
        operation_value(row)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("workspace_id", UUID(int=99)),
        ("operation_id", UUID(int=99)),
        ("task_id", UUID(int=99)),
        ("repository_id", UUID(int=99)),
        ("branch_ref", "refs/heads/other"),
        ("command_kind", "create_task_branch"),
        ("request_digest", "0" * 64),
        ("payload_digest", "0" * 64),
        ("selected_draft_digest", "0" * 64),
        ("draft_version", 2),
        ("inputs_ready", True),
        ("recovery_status", "reconciliation_required"),
        ("created_at", datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=1)),
        ("frozen_json", "{}"),
        ("planned_sha", "0" * 40),
        ("published_model_digest", "0" * 64),
        ("commit_bytes", b"unexpected recipe"),
    ],
)
def test_journal_hydration_rejects_conflicting_sql_projections(field: str, value: object) -> None:
    operation: ArchitectureOperation = prepared_operation()
    row: ArchitectureOperationRow = journal_row(operation)
    assert operation_value(row) == operation
    setattr(row, field, value)
    with pytest.raises(StoredDataCorrupt, match="architecture_operation_corrupt"):
        operation_value(row)


def proposal_row(record: ProposalRecord) -> ProposalRow:
    return ProposalRow(
        id=record.view.proposal_id,
        workspace_id=UUID(int=3),
        task_id=record.view.task_id,
        chat_id=record.view.chat_id,
        parent_id=record.view.parent_proposal_id,
        command_json=record.command.model_dump_json(),
        base_json=record.base_json,
        pins_json=record.pins_json,
        context_json=record.context_json,
        profile_json=record.profile_json,
        deadline=record.deadline,
        view_json=record.view.model_dump_json(),
        state=record.view.status,
    )


@pytest.mark.parametrize("field", ["state", "id", "task_id", "chat_id", "parent_id"])
def test_proposal_hydration_rejects_sql_json_disagreement(field: str) -> None:
    record: ProposalRecord = make_proposal(UUID(int=1), task_id=UUID(int=2))
    row: ProposalRow = proposal_row(record)
    setattr(row, field, "cancelled" if field == "state" else UUID(int=99))

    with pytest.raises(StoredDataCorrupt, match="proposal"):
        proposal_record(row)


def test_corrupt_ready_task_binding_is_reported_at_the_persistence_boundary() -> None:
    task: TaskRow = TaskRow(
        id=UUID(int=1),
        project_id=UUID(int=2),
        repository_id=UUID(int=3),
        branch_ref=f"refs/heads/task/{UUID(int=1)}",
        base_main_sha="a" * 40,
        head_sha=None,
        git_state="ready",
    )
    with pytest.raises(StoredDataCorrupt, match="task_binding_corrupt"):
        read_task_binding(task, UUID(int=4), UUID(int=3))


def decided_proposal(
    status: ProposalStatus, initial: ProposalRecord | None = None
) -> ProposalRecord:
    ready: ProposalRecord = ready_record(initial or make_proposal(UUID(int=1), task_id=UUID(int=2)))
    audit: ProposalDecisionAudit = ProposalDecisionAudit(
        reason="Reviewed",
        decision_actor_id=UUID(int=3),
        decision_actor_name="Reviewer",
        decided_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    if status == ProposalStatus.ACCEPTED:
        return ready.with_view(
            ready.view.accept(
                ProposalAcceptanceReceipt(
                    version=ready.view.base_version + 1, digest=ready.view.candidate_digest or ""
                ),
                audit,
            )
        )
    return ready.with_view(ready.view.with_decision(status, audit))


def test_proposal_writer_cannot_reopen_a_decided_state_via_dataclass_replace() -> None:
    record: ProposalRecord = decided_proposal(ProposalStatus.REJECTED)
    copied: ProposalView = replace(record.state, status=ProposalStatus.STALE).to_view()
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(proposal_row(record), copied)


def test_proposal_writer_cannot_rewrite_a_completed_acceptance_receipt() -> None:
    record: ProposalRecord = decided_proposal(ProposalStatus.ACCEPTED)
    copied: ProposalView = record.view.model_copy(
        update={"candidate_digest": "0" * 64, "accepted_digest": "0" * 64}
    )
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(proposal_row(record), copied)


@pytest.mark.parametrize("status", [ProposalStatus.ACCEPTED, ProposalStatus.REJECTED])
@pytest.mark.parametrize("initial_status", [ProposalStatus.RUNNING, ProposalStatus.NEEDS_INPUT])
def test_unready_proposal_writer_cannot_complete_with_a_human_decision(
    status: ProposalStatus, initial_status: ProposalStatus
) -> None:
    initial: ProposalRecord = make_proposal(UUID(int=1), task_id=UUID(int=2))
    if initial_status == ProposalStatus.NEEDS_INPUT:
        initial = initial.with_view(
            initial.view.model_copy(
                update={
                    "status": initial_status,
                    "question": "Clarify the missing decision",
                    "gap": "Missing evidence",
                    "dependent_decision": "Candidate assignment",
                }
            )
        )
    ready_input: ProposalRecord = initial.with_view(initial.state.generation_input())
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(proposal_row(initial), decided_proposal(status, ready_input).view)


def test_proposal_writer_cannot_reset_a_generated_state_to_running() -> None:
    record: ProposalRecord = ready_record(make_proposal(UUID(int=1), task_id=UUID(int=2)))
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(proposal_row(record), record.state.generation_input())


@pytest.mark.parametrize("changes", [{"request_text": "Different request"}, {"base_version": 2}])
def test_proposal_writer_preserves_its_original_identity_and_basis(
    changes: dict[str, object],
) -> None:
    record: ProposalRecord = ready_record(make_proposal(UUID(int=1), task_id=UUID(int=2)))
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(proposal_row(record), record.view.model_copy(update=changes))


def test_proposal_writer_can_refresh_actions_without_changing_a_terminal_receipt() -> None:
    record: ProposalRecord = decided_proposal(ProposalStatus.ACCEPTED)
    row: ProposalRow = proposal_row(record)
    write_view(row, record.view.with_actions(()))
    restored: ProposalRecord = proposal_record(row)
    assert restored.state.decision == record.state.decision
    assert restored.state.generation == record.state.generation
    assert restored.view.actions == ()
