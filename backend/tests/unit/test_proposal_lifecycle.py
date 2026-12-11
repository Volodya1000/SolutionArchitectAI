from datetime import UTC, datetime, timedelta

from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    DEADLINE_TERMINATION,
    RESTART_TERMINATION,
    deadline_termination,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalStatus


def test_deadline_is_inclusive_and_distinct_from_restart() -> None:
    deadline: datetime = datetime(2026, 12, 1, tzinfo=UTC)

    assert deadline_termination(deadline, deadline - timedelta(microseconds=1)) is None
    assert deadline_termination(deadline, deadline) == DEADLINE_TERMINATION
    assert deadline_termination(deadline, deadline + timedelta(seconds=1)) == DEADLINE_TERMINATION
    assert DEADLINE_TERMINATION.expected_status == ProposalStatus.RUNNING
    assert DEADLINE_TERMINATION.status == ProposalStatus.FAILED
    assert DEADLINE_TERMINATION.diagnostic == "deadline_exceeded"
    assert RESTART_TERMINATION.expected_status == ProposalStatus.RUNNING
    assert RESTART_TERMINATION.status == ProposalStatus.INTERRUPTED
    assert RESTART_TERMINATION.diagnostic == (
        "Выполнение прервано перезапуском. Запросите новый вариант."
    )
