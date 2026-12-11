"""Stored business state and its explicit mapping to the compatible flat card."""

from dataclasses import dataclass, replace
from uuid import UUID

from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAcceptanceReceipt,
    ProposalAction,
    ProposalBasis,
    ProposalDecisionAudit,
    ProposalDelta,
    ProposalEvidence,
    ProposalIdentity,
    ProposalStaleBase,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.domain.immutability import require_immutable


class ProposalExplanation(ImmutableDTO):
    rationale: str | None = None
    alternative: str | None = None
    question: str | None = None
    gap: str | None = None
    dependent_decision: str | None = None
    unknown_conditions: tuple[str, ...] = ()
    evidence: tuple[ProposalEvidence, ...] = ()


class ProposalChanges(ImmutableDTO):
    candidate_digest: str | None = None
    review_digest: str | None = None
    diff: tuple[ProposalDelta, ...] = ()
    affected_ids: tuple[UUID, ...] = ()
    affected_views: tuple[UUID, ...] = ()


class ProposalGeneration(ImmutableDTO):
    explanation: ProposalExplanation
    changes: ProposalChanges
    diagnostics: tuple[str, ...] = ()
    coverage: tuple[str, ...] = ()
    model_profile: str = ""


@dataclass(frozen=True)
class ProposalDecision:
    audit: ProposalDecisionAudit
    receipt: ProposalAcceptanceReceipt | None = None


@dataclass(frozen=True)
class ProposalState:
    identity: ProposalIdentity
    basis: ProposalBasis
    status: ProposalStatus
    generation: ProposalGeneration
    decision: ProposalDecision | None = None
    stale_base: ProposalStaleBase | None = None
    actions: tuple[ProposalAction, ...] = ()
    applicability_review_available: bool = False

    def __post_init__(self) -> None:
        # Construction and dataclasses.replace share the same wire/state contract.
        require_immutable(self)
        self.to_view()

    @classmethod
    def from_view(cls, view: ProposalView) -> "ProposalState":
        decision: ProposalDecision | None = None
        if (
            view.decision_actor_id is not None
            and view.decision_actor_name is not None
            and view.decided_at is not None
        ):
            decision = ProposalDecision(
                ProposalDecisionAudit(
                    reason=view.reason,
                    decision_actor_id=view.decision_actor_id,
                    decision_actor_name=view.decision_actor_name,
                    decided_at=view.decided_at,
                ),
                ProposalAcceptanceReceipt(
                    version=view.accepted_version, digest=view.accepted_digest
                )
                if view.accepted_version is not None and view.accepted_digest is not None
                else None,
            )
        return cls(
            ProposalIdentity.model_validate(view, from_attributes=True),
            ProposalBasis.model_validate(view, from_attributes=True),
            view.status,
            ProposalGeneration(
                explanation=ProposalExplanation.model_validate(view, from_attributes=True),
                changes=ProposalChanges.model_validate(view, from_attributes=True),
                diagnostics=view.diagnostics,
                coverage=view.coverage,
                model_profile=view.model_profile,
            ),
            decision,
            view.stale_base,
            view.actions,
            view.applicability_review_available,
        )

    def to_view(self) -> ProposalView:
        payload: dict[str, object] = {
            **self.identity.model_dump(),
            **self.basis.model_dump(),
            **self.generation.explanation.model_dump(),
            **self.generation.changes.model_dump(),
            "status": self.status,
            "diagnostics": self.generation.diagnostics,
            "coverage": self.generation.coverage,
            "model_profile": self.generation.model_profile,
            "stale_base": self.stale_base,
            "actions": self.actions,
            "applicability_review_available": self.applicability_review_available,
        }
        if self.decision is not None:
            payload.update(self.decision.audit.model_dump())
            if self.decision.receipt is not None:
                payload.update(
                    accepted_version=self.decision.receipt.version,
                    accepted_digest=self.decision.receipt.digest,
                )
        return ProposalView.model_validate(payload)

    def accept(
        self, receipt: ProposalAcceptanceReceipt, audit: ProposalDecisionAudit
    ) -> "ProposalState":
        if self.status != ProposalStatus.READY:
            raise ValueError("Only READY can be accepted")
        return replace(
            self, status=ProposalStatus.ACCEPTED, decision=ProposalDecision(audit, receipt)
        )

    def generation_input(self) -> ProposalView:
        """Reproduce historical generation inputs without changing the stored lifecycle."""
        return ProposalView.started(
            self.identity, self.basis, self.generation.coverage, self.generation.model_profile
        )

    def validate_successor(self, successor: "ProposalState") -> None:
        if self.identity != successor.identity or self.basis != successor.basis:
            raise ValueError("Proposal identity and basis are immutable")
        if self.status in {
            ProposalStatus.ACCEPTED,
            ProposalStatus.REJECTED,
            ProposalStatus.ALREADY_ACCOUNTED,
            ProposalStatus.SUPERSEDED,
        } and (self.status, self.generation, self.decision) != (
            successor.status,
            successor.generation,
            successor.decision,
        ):
            raise ValueError("A decided proposal and its receipt are immutable")
        if self.status != ProposalStatus.RUNNING and successor.status == ProposalStatus.RUNNING:
            raise ValueError("A generated proposal cannot return to running")
        if (
            successor.status in {ProposalStatus.ACCEPTED, ProposalStatus.REJECTED}
            and self.status != successor.status
            and self.status != ProposalStatus.READY
        ):
            raise ValueError("Only READY can complete with a human decision")

    def finish_generation(self, result: ProposalView) -> "ProposalState":
        if self.status != ProposalStatus.RUNNING or result.status not in {
            ProposalStatus.READY,
            ProposalStatus.NEEDS_INPUT,
            ProposalStatus.INVALID,
            ProposalStatus.ALREADY_ACCOUNTED,
            ProposalStatus.STALE,
        }:
            raise ValueError("Only a running generation can produce a result")
        state: ProposalState = ProposalState.from_view(result)
        if self.identity != state.identity or self.basis != state.basis:
            raise ValueError("Generation cannot change proposal identity or basis")
        return state
