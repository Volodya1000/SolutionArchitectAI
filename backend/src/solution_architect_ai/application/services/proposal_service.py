from datetime import UTC, datetime
from uuid import UUID

from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
    ProposalReasonRequired,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance import (
    ProposalAcceptance,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_applicability import (
    ProposalApplicability,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    command_digest,
    proposal_actions,
    proposal_receipt,
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_queries import (
    ProposalQueries,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.internal.workflows.proposals.generation import (
    ProposalGenerationWorkflow,
)
from solution_architect_ai.application.models.inbound.applicability_models import (
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.first_design import (
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalChoices,
    ProposalCommand,
    ProposalDecisionAudit,
    ProposalIndexItem,
    ProposalProgress,
    ProposalReceipt,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.proposals import require_rejection_reason


class ProposalService:
    def __init__(
        self,
        context: StoreContext[ProposalStore],
        queries: ProposalQueries,
        generation: ProposalGenerationWorkflow,
        actor: ActorContext,
        *,
        acceptance: ProposalAcceptance,
        applicability: ProposalApplicability,
    ) -> None:
        self.context: StoreContext[ProposalStore] = context
        self._queries: ProposalQueries = queries
        self._generation: ProposalGenerationWorkflow = generation
        self.actor: ActorContext = actor
        self._acceptance: ProposalAcceptance = acceptance
        self._applicability: ProposalApplicability = applicability

    async def choices(self, chat_id: UUID) -> ProposalChoices:
        return await self._queries.choices(chat_id)

    async def index(self) -> tuple[ProposalIndexItem, ...]:
        return await self._queries.index()

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        return await self._queries.messages(chat_id)

    async def progress(self, proposal_id: UUID) -> ProposalProgress:
        return await self._queries.progress(proposal_id)

    async def get(self, proposal_id: UUID) -> ProposalView:
        return self._actions(await self._queries.get(proposal_id))

    async def start(
        self, chat_id: UUID, command: StartProposal | StartFirstDesign | StartDialogue
    ) -> ProposalReceipt:
        return await self._generation.start(chat_id, command)

    def _actions(self, view: ProposalView) -> ProposalView:
        if view.discussion and view.status == ProposalStatus.STALE:
            return view.with_actions(())
        if view.discussion and self.actor.can_write and view.status == ProposalStatus.REJECTED:
            return view.with_actions((ProposalAction.REVISE,))
        return view.with_actions(
            proposal_actions(
                view.status,
                write=self.actor.can_write,
                accept=not (view.first_design and view.first_design.needs_consent),
            )
        )

    async def accept(self, proposal_id: UUID, command: ProposalCommand) -> ProposalView:
        ensure_can_write(self.actor)
        return self._actions(await self._acceptance.accept(proposal_id, command))

    async def applicability(self, proposal_id: UUID) -> ApplicabilityView:
        return await self._applicability.get(proposal_id)

    async def confirm_applicability(
        self, proposal_id: UUID, command: ConfirmApplicability
    ) -> ProposalView:
        return self._actions(await self._applicability.confirm(proposal_id, command))

    async def decide(
        self, proposal_id: UUID, action: ProposalAction, command: ProposalCommand
    ) -> ProposalReceipt:
        ensure_can_write(self.actor)
        store: ProposalStore
        async with self.context.open() as store:
            await store.lock_commands()
            record: ProposalRecord = await store.get(proposal_id, lock=True)
            digest: str = command_digest(
                self.actor.id,
                self.actor.task_id,
                record.view.chat_id,
                f"{action}/{proposal_id}",
                command,
            )
            replay: ProposalReceipt | None = await store.replay(command.operation_id, digest)
            if replay is not None:
                return replay
            if (
                record.view.base_version != command.expected_version
                or record.view.review_digest != command.expected_review_digest
            ):
                raise ProposalFailure(
                    ProposalErrorCode.REVIEW_CONFLICT,
                    "Откройте точную карточку предложения ещё раз",
                )
            if action == ProposalAction.REJECT:
                validate_reason(record.view, command.reason)
            status: ProposalStatus = require_transition(record.view.status, action)
            audit: ProposalDecisionAudit = ProposalDecisionAudit(
                reason=command.reason,
                decision_actor_id=self.actor.id,
                decision_actor_name=self.actor.name,
                decided_at=datetime.now(UTC),
            )
            view: ProposalView = record.view.with_decision(status, audit)
            await store.decision(view, command.operation_id, digest, action)
        if action == ProposalAction.CANCEL:
            self._generation.cancel(proposal_id)
        return proposal_receipt(view)


def validate_reason(view: ProposalView, reason: str | None) -> None:
    try:
        require_rejection_reason(ProposalStatus.REJECTED, reason)
    except ValueError:
        raise ProposalReasonRequired() from None
    if view.design_scope == "architecture_dialogue" and len((reason or "").split()) < 2:
        raise ProposalReasonRequired()
