from datetime import UTC, datetime
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.clarification_models import RiskView
from solution_architect_ai.application.models.inbound.mitigation_review import (
    ConfirmMitigation,
    MitigationBasis,
    MitigationCommand,
    MitigationEvent,
    MitigationProposal,
    MitigationReview,
    ProposeMitigation,
    RefineMitigation,
    RejectMitigation,
)


def review_mitigation(
    current: MitigationBasis,
    events: tuple[MitigationEvent, ...],
    *,
    current_question: bool,
    can_write: bool,
) -> MitigationReview:
    available: bool = (
        current_question
        and current.risk.status == "open"
        and current.decision.kind == "assumption"
        and current.decision.resolution == "pending"
    )
    pending: bool = bool(events and events[-1].action in ("propose", "refine"))
    return MitigationReview(
        current=current,
        events=events,
        available=available and can_write,
        stale=pending and (not available or events[-1].proposal.before != current),
    )


def pending_proposal(review: MitigationReview) -> MitigationProposal | None:
    if not review.events:
        return None
    last: MitigationEvent = review.events[-1]
    return last.proposal if last.action in ("propose", "refine") else None


def selected_basis(review: MitigationReview, command: MitigationCommand) -> MitigationBasis:
    pending: MitigationProposal | None = pending_proposal(review)
    if isinstance(command, ProposeMitigation):
        if pending is not None and not review.stale:
            raise ClarificationConflict("mitigation_review_changed")
        return review.current
    if pending is None or pending.proposal_id != command.proposal_id:
        raise ClarificationConflict("mitigation_review_changed")
    if isinstance(command, RejectMitigation):
        return pending.before
    return review.current


def validate_target(review: MitigationReview, command: MitigationCommand) -> None:
    if command.expected_version != (review.events[-1].version if review.events else 0):
        raise ClarificationConflict("mitigation_review_changed")
    if not review.available and not isinstance(command, RejectMitigation):
        raise ClarificationConflict("stale_mitigation_basis")
    if review.stale and isinstance(command, RefineMitigation | ConfirmMitigation):
        raise ClarificationConflict("stale_mitigation_basis")
    basis: MitigationBasis = selected_basis(review, command)
    expected: tuple[UUID, int, int] = (
        command.decision_id,
        command.expected_decision_revision,
        command.expected_risk_revision,
    )
    if expected != (basis.decision.decision_id, basis.decision.revision, basis.risk.revision):
        raise ClarificationConflict("stale_mitigation_basis")


def mitigation_event(
    review: MitigationReview, command: MitigationCommand, actor: ActorContext
) -> MitigationEvent:
    validate_target(review, command)
    proposal: MitigationProposal
    result: RiskView | None = None
    if isinstance(command, ProposeMitigation | RefineMitigation):
        if command.content.mitigation == review.current.risk.mitigation:
            raise ClarificationConflict("mitigation_unchanged")
        proposal = MitigationProposal(
            proposal_id=uuid4(), before=review.current, content=command.content
        )
    else:
        proposal = review.events[-1].proposal
        if isinstance(command, ConfirmMitigation):
            result = review.current.risk.model_copy(
                update={
                    "revision": review.current.risk.revision + 1,
                    "mitigation": proposal.content.mitigation,
                }
            )
    return MitigationEvent(
        operation_id=command.operation_id,
        version=command.expected_version + 1,
        author_id=actor.id,
        author=actor.name,
        created_at=datetime.now(UTC),
        action=command.action,
        proposal=proposal,
        reason=command.reason if isinstance(command, RejectMitigation) else None,
        result=result,
    )
