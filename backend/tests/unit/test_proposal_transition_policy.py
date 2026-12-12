import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal, TypedDict, cast
from uuid import UUID

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.proposals import proposal_record, ready_record
from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.errors.proposal_errors import ProposalFailure
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    RESTART_TERMINATION,
    proposal_actions,
    require_transition,
)
from solution_architect_ai.application.internal.models.proposal_state import (
    ProposalDecision,
    ProposalState,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAcceptanceReceipt,
    ProposalAction,
    ProposalDecisionAudit,
    ProposalStaleBase,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.proposals import ProposalTransition
from solution_architect_ai.persistence.proposals.mapping import proposal_record as read_record
from solution_architect_ai.persistence.proposals.mapping import terminate_attempt, write_view
from solution_architect_ai.persistence.proposals.models import ProposalRow


class ArchivedProposal(TypedDict):
    status: ProposalStatus
    record_json: str


class ProposalArchive(TypedDict):
    source_sha: str
    records: list[ArchivedProposal]


ARCHIVE: Final[ProposalArchive] = TypeAdapter(ProposalArchive).validate_json(
    (Path(__file__).parents[1] / "fixtures/backend_refactor/proposal-decisions.json").read_text(
        encoding="utf-8"
    )
)


def audit(reason: str | None = "Reviewed") -> ProposalDecisionAudit:
    return ProposalDecisionAudit(
        reason=reason,
        decision_actor_id=UUID(int=2),
        decision_actor_name="Reviewer",
        decided_at=datetime(2026, 12, 2, tzinfo=UTC),
    )


def stored_row(record: ProposalRecord) -> ProposalRow:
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
        candidate_json=record.candidate_json,
        response_json=record.response_json,
        applicability_json=record.applicability_json,
    )


@pytest.mark.parametrize(
    "status", [ProposalStatus.CANCELLED, ProposalStatus.FAILED, ProposalStatus.INTERRUPTED]
)
@pytest.mark.parametrize("construction", ["replace", "model_copy", "constructor"])
def test_stopped_generation_cannot_become_ready_at_writer(
    status: ProposalStatus, construction: Literal["replace", "model_copy", "constructor"]
) -> None:
    running: ProposalRecord = proposal_record(UUID(int=1))
    stopped: ProposalRecord = replace(running, state=replace(running.state, status=status))
    ready: ProposalState = ready_record(running).state
    if construction == "replace":
        successor: ProposalState = replace(
            stopped.state, status=ready.status, generation=ready.generation
        )
    elif construction == "model_copy":
        successor = ProposalState.from_view(
            stopped.view.model_copy(update=ready.to_view().model_dump())
        )
    else:
        successor = ProposalState(ready.identity, ready.basis, ready.status, ready.generation)
    row: ProposalRow = stored_row(stopped)
    before: str = row.view_json
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(row, successor.to_view())
    assert row.view_json == before
    assert row.state == status


@pytest.mark.parametrize(
    "changes",
    [
        {"candidate_digest": "0" * 64, "accepted_digest": "0" * 64},
        {"review_digest": "0" * 64},
        {"diff": ({"path": "/other", "before": None, "after": "substituted"},)},
        {"rationale": "Substituted candidate explanation"},
    ],
)
def test_acceptance_cannot_substitute_previously_reviewed_result(
    changes: dict[str, object],
) -> None:
    ready: ProposalRecord = ready_record(proposal_record(UUID(int=1)))
    accepted: ProposalView = ready.view.accept(
        ProposalAcceptanceReceipt(
            version=ready.view.base_version + 1, digest=ready.view.candidate_digest or ""
        ),
        audit(),
    )
    substituted: ProposalView = ProposalView.model_validate(accepted.model_dump() | changes)
    with pytest.raises(ValueError, match=r"immutable|reviewed"):
        ready.state.validate_successor(ProposalState.from_view(substituted))
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(stored_row(ready), substituted)


@pytest.mark.parametrize("reason", [None, "", " ", "\n\t"])
def test_rejection_requires_a_meaningful_reason_in_state_and_wire(reason: str | None) -> None:
    ready: ProposalRecord = ready_record(proposal_record(UUID(int=1)))
    with pytest.raises(ValueError, match="reason"):
        ready.view.with_decision(ProposalStatus.REJECTED, audit(reason))
    with pytest.raises(ValueError, match="reason"):
        replace(
            ready.state, status=ProposalStatus.REJECTED, decision=ProposalDecision(audit(reason))
        )
    with pytest.raises(ValueError, match="reason"):
        ProposalView.model_validate(
            ready.view.model_dump()
            | audit(reason).model_dump()
            | {"status": ProposalStatus.REJECTED}
        )


def test_running_proposal_cannot_already_contain_a_question() -> None:
    running: ProposalView = proposal_record(UUID(int=1)).view
    with pytest.raises(ValueError, match="running proposal"):
        ProposalView.model_validate(running.model_dump() | {"question": "Which scope?"})


def test_ready_candidate_cannot_also_ask_for_clarification() -> None:
    ready: ProposalView = ready_record(proposal_record(UUID(int=1))).view
    with pytest.raises(ValueError, match="clarification"):
        ProposalView.model_validate(ready.model_dump() | {"question": "Which scope?"})


@pytest.mark.parametrize("missing", ["question", "gap", "dependent_decision"])
def test_needs_input_requires_a_complete_clarification(missing: str) -> None:
    initial: ProposalRecord = proposal_record(UUID(int=1))
    pending: ProposalState = state_for(ProposalStatus.NEEDS_INPUT, initial)
    with pytest.raises(ValueError, match="NEEDS_INPUT"):
        ProposalView.model_validate(pending.to_view().model_dump() | {missing: None})


# Expectations are independent of the product transition table.
NORMAL_TARGETS: Final[dict[ProposalStatus, set[ProposalStatus]]] = {
    ProposalStatus.RUNNING: {
        ProposalStatus.READY,
        ProposalStatus.NEEDS_INPUT,
        ProposalStatus.INVALID,
        ProposalStatus.ALREADY_ACCOUNTED,
        ProposalStatus.STALE,
        ProposalStatus.CANCELLED,
        ProposalStatus.FAILED,
        ProposalStatus.INTERRUPTED,
    },
    ProposalStatus.READY: {
        ProposalStatus.ACCEPTED,
        ProposalStatus.REJECTED,
        ProposalStatus.STALE,
        ProposalStatus.SUPERSEDED,
    },
    ProposalStatus.NEEDS_INPUT: {ProposalStatus.SUPERSEDED},
    ProposalStatus.INVALID: {ProposalStatus.SUPERSEDED},
    ProposalStatus.STALE: {ProposalStatus.SUPERSEDED},
    ProposalStatus.FAILED: {ProposalStatus.SUPERSEDED},
    ProposalStatus.INTERRUPTED: {ProposalStatus.SUPERSEDED},
    ProposalStatus.CANCELLED: {ProposalStatus.SUPERSEDED},
}
REVIEW_TARGETS: Final[set[ProposalStatus]] = {ProposalStatus.READY, ProposalStatus.NEEDS_INPUT}


def state_for(status: ProposalStatus, initial: ProposalRecord) -> ProposalState:
    if status == ProposalStatus.RUNNING:
        return initial.state
    ready: ProposalRecord = ready_record(initial)
    if status == ProposalStatus.NEEDS_INPUT:
        return ProposalState.from_view(
            ProposalView.model_validate(
                initial.view.model_dump()
                | {
                    "status": status,
                    "question": "Which obligation applies?",
                    "gap": "Ambiguous scope",
                    "dependent_decision": "Assignment",
                }
            )
        )
    if status == ProposalStatus.ACCEPTED:
        return ready.state.accept(
            ProposalAcceptanceReceipt(
                version=ready.view.base_version + 1, digest=ready.view.candidate_digest or ""
            ),
            audit(),
        )
    return replace(
        ready.state,
        status=status,
        decision=ProposalDecision(audit()) if status == ProposalStatus.REJECTED else None,
    )


def successor_for(
    status: ProposalStatus, previous: ProposalState, initial: ProposalRecord
) -> ProposalState:
    if status == previous.status:
        return previous
    if status in {
        ProposalStatus.RUNNING,
        ProposalStatus.READY,
        ProposalStatus.NEEDS_INPUT,
        ProposalStatus.ACCEPTED,
        ProposalStatus.REJECTED,
    }:
        return state_for(status, initial)
    return replace(previous, status=status, decision=None)


@pytest.mark.parametrize("previous_status", list(ProposalStatus))
@pytest.mark.parametrize("successor_status", list(ProposalStatus))
@pytest.mark.parametrize("applicability", [False, True])
def test_state_and_writer_transition_matrix(
    previous_status: ProposalStatus, successor_status: ProposalStatus, applicability: bool
) -> None:
    initial: ProposalRecord = proposal_record(UUID(int=1))
    previous: ProposalState = state_for(previous_status, initial)
    successor: ProposalState = successor_for(successor_status, previous, initial)
    row: ProposalRow = stored_row(replace(initial, state=previous))
    transition: ProposalTransition | None = (
        ProposalTransition.APPLICABILITY if applicability else None
    )
    allowed: bool = (
        (
            previous_status in {ProposalStatus.READY, ProposalStatus.NEEDS_INPUT}
            and successor_status in REVIEW_TARGETS
        )
        if applicability
        else (
            previous_status == successor_status
            or successor_status in NORMAL_TARGETS.get(previous_status, set())
        )
    )
    if allowed:
        previous.validate_successor(successor, transition=transition)
        write_view(row, successor.to_view(), transition=transition)
        assert read_record(row).state == successor
    else:
        before: str = row.view_json
        with pytest.raises(ValueError, match="transition"):
            previous.validate_successor(successor, transition=transition)
        with pytest.raises(StoredDataCorrupt, match="transition"):
            write_view(row, successor.to_view(), transition=transition)
        assert row.view_json == before
        assert row.state == previous_status


@pytest.mark.parametrize("status", [ProposalStatus.READY, ProposalStatus.NEEDS_INPUT])
def test_applicability_can_replace_candidate_only_on_its_own_writer_path(
    status: ProposalStatus,
) -> None:
    initial: ProposalRecord = proposal_record(UUID(int=1))
    previous: ProposalState = state_for(status, initial)
    revised: ProposalView = ready_record(initial).view.model_copy(
        update={
            "candidate_digest": "0" * 64,
            "review_digest": "1" * 64,
            "diff": ({"path": "/applicability", "before": "unresolved", "after": "reviewed"},),
        }
    )
    row: ProposalRow = stored_row(replace(initial, state=previous))
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(row, revised)
    write_view(row, revised, transition=ProposalTransition.APPLICABILITY)
    checked: ProposalState = read_record(row).state
    assert checked.generation.changes.candidate_digest == "0" * 64
    receipt: ProposalAcceptanceReceipt = ProposalAcceptanceReceipt(
        version=revised.base_version + 1, digest="0" * 64
    )
    accepted: ProposalState = checked.accept(receipt, audit())
    write_view(row, accepted.to_view())
    assert read_record(row).state == accepted
    # The receipt of the original candidate cannot be used after the review.
    with pytest.raises(ValueError, match="reviewed candidate"):
        checked.accept(ProposalAcceptanceReceipt(version=receipt.version, digest="e" * 64), audit())


@pytest.mark.parametrize("status", list(ProposalStatus))
@pytest.mark.parametrize("action", list(ProposalAction))
def test_human_actions_follow_the_same_policy(
    status: ProposalStatus, action: ProposalAction
) -> None:
    expected: dict[ProposalAction, ProposalStatus] = {}
    if status == ProposalStatus.RUNNING:
        expected = {ProposalAction.CANCEL: ProposalStatus.CANCELLED}
    elif status == ProposalStatus.READY:
        expected = {
            ProposalAction.REJECT: ProposalStatus.REJECTED,
            ProposalAction.REVISE: ProposalStatus.SUPERSEDED,
            ProposalAction.ACCEPT: ProposalStatus.ACCEPTED,
        }
    elif status in {
        ProposalStatus.NEEDS_INPUT,
        ProposalStatus.INVALID,
        ProposalStatus.STALE,
        ProposalStatus.FAILED,
        ProposalStatus.INTERRUPTED,
        ProposalStatus.CANCELLED,
    }:
        expected = {ProposalAction.REVISE: ProposalStatus.SUPERSEDED}
    assert proposal_actions(status, write=True, accept=True) == tuple(expected)
    assert not proposal_actions(status, write=False, accept=True)
    assert proposal_actions(status, write=True) == tuple(
        a for a in expected if a != ProposalAction.ACCEPT
    )
    if action in expected:
        assert require_transition(status, action) == expected[action]
        assert require_transition(status, action.value) == expected[action]
    else:
        with pytest.raises(ProposalFailure, match="Предложение уже решено"):
            require_transition(status, action)
        with pytest.raises(ProposalFailure, match="Предложение уже решено"):
            require_transition(status, action.value)


def test_unknown_legacy_action_is_a_state_conflict() -> None:
    with pytest.raises(ProposalFailure, match="Предложение уже решено"):
        require_transition(ProposalStatus.READY, "unknown")


@pytest.mark.parametrize("status", list(ProposalStatus))
def test_same_status_does_not_allow_rewriting_a_generation(status: ProposalStatus) -> None:
    initial: ProposalRecord = proposal_record(UUID(int=1))
    previous: ProposalState = state_for(status, initial)
    changed: ProposalState = replace(
        previous,
        generation=previous.generation.model_copy(
            update={
                "model_profile": "unreviewed profile",
            }
        ),
    )
    with pytest.raises(ValueError, match="immutable"):
        previous.validate_successor(changed)


@pytest.mark.parametrize("field", ["identity", "basis", "generation", "decision"])
def test_finished_acceptance_cannot_be_rewritten(field: str) -> None:
    initial: ProposalRecord = proposal_record(UUID(int=1))
    accepted: ProposalState = state_for(ProposalStatus.ACCEPTED, initial)
    successor: ProposalState
    if field == "identity":
        successor = replace(
            accepted, identity=accepted.identity.model_copy(update={"request_text": "Other"})
        )
    elif field == "basis":
        successor = replace(
            accepted, basis=accepted.basis.model_copy(update={"base_digest": "0" * 64})
        )
    elif field == "generation":
        successor = replace(
            accepted, generation=accepted.generation.model_copy(update={"coverage": ("Other",)})
        )
    else:
        successor = replace(
            accepted,
            decision=ProposalDecision(
                audit("Different audit"), accepted.decision.receipt if accepted.decision else None
            ),
        )
    row: ProposalRow = stored_row(replace(initial, state=accepted))
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(row, successor.to_view())


def test_finished_acceptance_cannot_change_its_base_comparison() -> None:
    initial: ProposalRecord = proposal_record(UUID(int=1))
    accepted: ProposalState = state_for(ProposalStatus.ACCEPTED, initial)
    successor: ProposalState = replace(
        accepted, stale_base=ProposalStaleBase(version=9, digest="0" * 64)
    )
    row: ProposalRow = stored_row(replace(initial, state=accepted))
    with pytest.raises(StoredDataCorrupt, match="transition"):
        write_view(row, successor.to_view())


@pytest.mark.parametrize("case", ARCHIVE["records"], ids=lambda case: case["status"])
def test_archived_proposals_preserve_wire_bytes(case: ArchivedProposal) -> None:
    adapter: TypeAdapter[ProposalRecord] = TypeAdapter(ProposalRecord)
    record: ProposalRecord = adapter.validate_json(case["record_json"])
    assert record.view.status == case["status"]
    assert adapter.dump_json(record).decode() == case["record_json"]
    assert read_record(stored_row(record)) == record


@pytest.mark.parametrize(
    "field", ["reason", "decision_actor_id", "decision_actor_name", "decided_at"]
)
def test_historical_rejection_requires_reason_and_complete_audit(field: str) -> None:
    archived: ArchivedProposal = next(
        case for case in ARCHIVE["records"] if case["status"] == ProposalStatus.REJECTED
    )
    record: ProposalRecord = TypeAdapter(ProposalRecord).validate_json(archived["record_json"])
    row: ProposalRow = stored_row(record)
    assert read_record(row) == record
    payload: dict[str, object] = record.view.model_dump()
    payload.pop(field)
    # Never invent an actor or a reason for a corrupt archived decision.
    row.view_json = json.dumps(payload, default=str)
    with pytest.raises(StoredDataCorrupt, match="snapshot"):
        read_record(row)


@pytest.mark.parametrize("field", ["status", "actions", "availability"])
def test_internal_construction_rejects_untyped_lifecycle_values(field: str) -> None:
    state: ProposalState = proposal_record(UUID(int=1)).state
    if field == "status":
        with pytest.raises(ValueError, match="lifecycle vocabulary"):
            replace(state, status=cast(ProposalStatus, "unknown"))
    elif field == "actions":
        with pytest.raises(ValueError, match="lifecycle vocabulary"):
            replace(state, actions=cast(tuple[ProposalAction, ...], ("unknown",)))
    else:
        with pytest.raises(ValueError, match="boolean"):
            replace(state, applicability_review_available=cast(bool, 7))


@pytest.mark.parametrize("status", [ProposalStatus.ACCEPTED, ProposalStatus.SUPERSEDED])
def test_generic_decision_cannot_accept_or_replace_a_proposal(status: ProposalStatus) -> None:
    ready: ProposalRecord = ready_record(proposal_record(UUID(int=1)))
    with pytest.raises(ValueError, match="decision transition"):
        ready.view.with_decision(status, audit())


@pytest.mark.parametrize(
    "changes",
    [
        {"request_text": "Another request"},
        {"expected_version": 8},
        {"expected_digest": "0" * 64},
        {"requirement_id": UUID(int=9)},
        {"requirement_revision": 4},
        {"view_id": UUID(int=9)},
        {"design_scope": "data_flows"},
        {"design_scope": "data_flows", "data_subject_id": UUID(int=9)},
        {"design_scope": "interactions", "interaction_subject_id": UUID(int=9)},
        {"source_sketch_id": UUID(int=9)},
        {"parent_proposal_id": UUID(int=9), "feedback": "Revise ownership"},
    ],
)
def test_hydration_rejects_a_different_frozen_command(changes: dict[str, object]) -> None:
    record: ProposalRecord = proposal_record(UUID(int=1))
    row: ProposalRow = stored_row(record)
    row.command_json = record.command.model_copy(update=changes).model_dump_json()
    with pytest.raises(StoredDataCorrupt, match="snapshot"):
        read_record(row)


@pytest.mark.parametrize("field", ["proposal_id", "task_id", "chat_id", "parent_proposal_id"])
def test_writer_cannot_target_another_stored_identity(field: str) -> None:
    record: ProposalRecord = proposal_record(UUID(int=1))
    row: ProposalRow = stored_row(record)
    before: str = row.view_json
    view: ProposalView = record.view.model_copy(update={field: UUID(int=99)})
    with pytest.raises(StoredDataCorrupt, match="snapshot"):
        write_view(row, view)
    assert row.view_json == before


@pytest.mark.parametrize(
    "status",
    [
        ProposalStatus.CANCELLED,
        ProposalStatus.FAILED,
        ProposalStatus.INTERRUPTED,
        ProposalStatus.READY,
    ],
)
def test_late_restart_does_not_overwrite_a_finished_attempt(status: ProposalStatus) -> None:
    record: ProposalRecord = proposal_record(UUID(int=1))
    row: ProposalRow = stored_row(replace(record, state=state_for(status, record)))
    before: str = row.view_json
    terminate_attempt(row, RESTART_TERMINATION)
    assert row.view_json == before
    assert row.state == status
