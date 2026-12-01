from dataclasses import replace
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.proposal_lifecycle import (
    command_digest,
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalBasePins,
    require_same_proposal_base,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    StartProposal,
)


def test_start_requires_explicit_evidence_and_exact_revision() -> None:
    identity: UUID = UUID(int=1)
    payload: dict[str, object] = {
        "operation_id": str(identity),
        "request_text": " Выбрать исполнителя ",
        "expected_version": 1,
        "expected_digest": "a" * 64,
        "requirement_id": str(identity),
        "requirement_revision": 1,
        "view_id": str(identity),
        "confirm_evidence": True,
    }
    command: StartProposal = StartProposal.model_validate(payload)
    assert command.request_text == "Выбрать исполнителя"
    for changed in (
        {"confirm_evidence": False},
        {"confirm_evidence": 1},
        {"requirement_revision": 0},
        {"expected_digest": "abc"},
        {"request_text": " "},
        {"repository_path": "/untrusted/repository"},
        {"feedback": "Исправь"},
    ):
        with pytest.raises(ValidationError):
            StartProposal.model_validate({**payload, **changed})


def test_journal_digest_binds_actor_action_scope_and_body() -> None:
    command: ProposalCommand = ProposalCommand(
        operation_id=UUID(int=1),
        expected_version=2,
        expected_review_digest="a" * 64,
        reason="Проверить ответственность",
    )
    baseline: str = command_digest(UUID(int=2), UUID(int=3), UUID(int=4), "reject", command)
    assert len(baseline) == 64
    assert baseline == command_digest(UUID(int=2), UUID(int=3), UUID(int=4), "reject", command)
    assert baseline != command_digest(UUID(int=5), UUID(int=3), UUID(int=4), "reject", command)
    assert baseline != command_digest(UUID(int=2), UUID(int=5), UUID(int=4), "reject", command)
    assert baseline != command_digest(UUID(int=2), UUID(int=3), UUID(int=5), "reject", command)
    assert baseline != command_digest(UUID(int=2), UUID(int=3), UUID(int=4), "accept", command)


@pytest.mark.parametrize("state", ["rejected", "superseded", "accepted", "cancelled", "invalid"])
def test_resolved_proposal_cannot_be_accepted(state: str) -> None:
    with pytest.raises(ArchitectureFailure) as error:
        require_transition(state, "accept")
    assert error.value.code == "proposal_state_conflict"


def test_review_and_cancel_have_disjoint_transitions() -> None:
    assert require_transition("ready", "reject") == "rejected"
    assert require_transition("running", "cancel") == "cancelled"
    assert require_transition("needs_input", "revise") == "superseded"
    with pytest.raises(ArchitectureFailure):
        require_transition("ready", "cancel")


def test_same_draft_digest_does_not_hide_changed_git_base() -> None:
    pins: ProposalBasePins = ProposalBasePins(
        2, "a" * 64, "b" * 40, "c" * 40, "c" * 40, "c" * 40, "b" * 40, ()
    )
    require_same_proposal_base(pins, pins)
    variants: tuple[ProposalBasePins, ...] = (
        replace(pins, literal_base_head="d" * 40),
        replace(pins, effective_base_head="d" * 40),
        replace(pins, observed_head="d" * 40),
        replace(pins, recorded_head="d" * 40),
        replace(pins, base_main_sha="d" * 40),
    )
    for changed in variants:
        with pytest.raises(ArchitectureFailure) as error:
            require_same_proposal_base(pins, changed)
        assert error.value.code == "proposal_base_changed"
