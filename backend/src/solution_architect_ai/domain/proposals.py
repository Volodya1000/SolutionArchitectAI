"""Pure proposal invariants and the single operation-specific transition policy."""

from enum import StrEnum
from typing import Final


class ProposalStatus(StrEnum):
    RUNNING = "running"
    READY = "ready"
    NEEDS_INPUT = "needs_input"
    INVALID = "invalid"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    STALE = "stale"
    ALREADY_ACCOUNTED = "already_accounted"
    ACCEPTED = "accepted"


class ProposalAction(StrEnum):
    CANCEL = "cancel"
    REJECT = "reject"
    REVISE = "revise"
    ACCEPT = "accept"


class ProposalTransition(StrEnum):
    GENERATION = "generation"
    APPLICABILITY = "applicability"
    ACCEPT = "accept"
    REJECT = "reject"
    CANCEL = "cancel"
    TERMINATE = "terminate"
    STALE = "stale"
    REVISE = "revise"


GENERATION_RESULTS: Final[frozenset[ProposalStatus]] = frozenset(
    {
        ProposalStatus.READY,
        ProposalStatus.NEEDS_INPUT,
        ProposalStatus.INVALID,
        ProposalStatus.ALREADY_ACCOUNTED,
        ProposalStatus.STALE,
    }
)
_REVISION: Final[dict[ProposalTransition, frozenset[ProposalStatus]]] = {
    ProposalTransition.REVISE: frozenset({ProposalStatus.SUPERSEDED})
}
# The saved scope review can resolve or reopen applicability. Other preview
# outcomes remain generation/read diagnostics, outside the stored review contract.
_APPLICABILITY: Final[frozenset[ProposalStatus]] = frozenset(
    {ProposalStatus.READY, ProposalStatus.NEEDS_INPUT}
)
_TRANSITIONS: Final[dict[ProposalStatus, dict[ProposalTransition, frozenset[ProposalStatus]]]] = {
    ProposalStatus.RUNNING: {
        ProposalTransition.GENERATION: GENERATION_RESULTS,
        ProposalTransition.CANCEL: frozenset({ProposalStatus.CANCELLED}),
        ProposalTransition.TERMINATE: frozenset(
            {ProposalStatus.FAILED, ProposalStatus.INTERRUPTED}
        ),
    },
    ProposalStatus.READY: {
        ProposalTransition.REJECT: frozenset({ProposalStatus.REJECTED}),
        **_REVISION,
        ProposalTransition.ACCEPT: frozenset({ProposalStatus.ACCEPTED}),
        ProposalTransition.STALE: frozenset({ProposalStatus.STALE}),
        ProposalTransition.APPLICABILITY: _APPLICABILITY,
    },
    ProposalStatus.NEEDS_INPUT: {
        **_REVISION,
        ProposalTransition.APPLICABILITY: _APPLICABILITY,
    },
    ProposalStatus.INVALID: _REVISION,
    ProposalStatus.STALE: _REVISION,
    ProposalStatus.FAILED: _REVISION,
    ProposalStatus.INTERRUPTED: _REVISION,
    ProposalStatus.CANCELLED: _REVISION,
}


def transition_targets(
    status: ProposalStatus, transition: ProposalTransition
) -> frozenset[ProposalStatus]:
    return _TRANSITIONS.get(status, {}).get(transition, frozenset())


def validate_proposal_transition(
    previous: ProposalStatus,
    successor: ProposalStatus,
    transition: ProposalTransition | None = None,
) -> None:
    # No operation means a normal writer update; applicability must be explicit.
    if transition is not None:
        allowed: bool = successor in transition_targets(previous, transition)
    else:
        allowed = previous == successor or any(
            successor in targets
            for operation, targets in _TRANSITIONS.get(previous, {}).items()
            if operation != ProposalTransition.APPLICABILITY
        )
    if not allowed:
        raise ValueError("Invalid proposal status transition: cannot change state")


def action_target(status: ProposalStatus, action: ProposalAction | str) -> ProposalStatus | None:
    if action not in ProposalAction:
        return None
    return next(iter(transition_targets(status, ProposalTransition(action))), None)


def available_actions(status: ProposalStatus) -> tuple[ProposalAction, ...]:
    return tuple(
        ProposalAction(operation.value)
        for operation in _TRANSITIONS.get(status, {})
        if operation.value in ProposalAction
    )


def can_change_status(status: ProposalStatus) -> bool:
    return bool(_TRANSITIONS.get(status))


def validate_generation_content(
    status: ProposalStatus,
    candidate: tuple[str | None, str | None, str | None, str | None],
    clarification: tuple[str | None, str | None, str | None],
    *,
    has_diff: bool,
) -> None:
    question: str | None = clarification[0]
    _validate_clarification_content(candidate, question)
    missing_candidate: bool = None in candidate or not has_diff
    has_result: bool = any(value is not None for value in (*candidate, question))
    missing_clarification: bool = None in clarification
    if status in {ProposalStatus.READY, ProposalStatus.ACCEPTED} and missing_candidate:
        raise ValueError("READY requires a candidate, review digest and changes")
    if status == ProposalStatus.RUNNING and has_result:
        raise ValueError("A running proposal cannot contain a generation result")
    if status == ProposalStatus.NEEDS_INPUT and missing_clarification:
        raise ValueError("NEEDS_INPUT requires a question, gap and dependent decision")


def _validate_clarification_content(
    candidate: tuple[str | None, str | None, str | None, str | None], question: str | None
) -> None:
    digest, _review, rationale, alternative = candidate
    if question is not None and any(
        value is not None for value in (digest, rationale, alternative)
    ):
        raise ValueError("A clarification cannot also present a candidate")


def require_rejection_reason(status: ProposalStatus, reason: str | None) -> None:
    if status == ProposalStatus.REJECTED and (reason is None or not reason.strip()):
        raise ValueError("Rejection requires a meaningful reason")


def validate_decision_content(
    status: ProposalStatus,
    reason: str | None,
    has_audit: bool,
    receipt: tuple[int, str] | None,
    candidate_digest: str | None,
    base_version: int,
) -> None:
    require_rejection_reason(status, reason)
    if status in {ProposalStatus.ACCEPTED, ProposalStatus.REJECTED} and not has_audit:
        raise ValueError("A human decision requires an audit")
    if status == ProposalStatus.ACCEPTED:
        _validate_acceptance_receipt(receipt, candidate_digest, base_version)
    elif receipt is not None:
        raise ValueError("Only ACCEPTED can contain an acceptance receipt")


def _validate_acceptance_receipt(
    receipt: tuple[int, str] | None, candidate_digest: str | None, base_version: int
) -> None:
    if receipt is None:
        raise ValueError("ACCEPTED requires an acceptance receipt")
    if receipt[1] != candidate_digest:
        raise ValueError("Acceptance must identify the reviewed candidate")
    if receipt[0] != base_version + 1:
        raise ValueError("Acceptance receipt must extend the reviewed base")
