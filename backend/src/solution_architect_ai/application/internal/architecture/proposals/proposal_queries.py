from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.dialogue.amend import review_plan
from solution_architect_ai.application.internal.architecture.dialogue.context import (
    dialogue_context,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_applicability import (
    current_readiness_view,
    review_available,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    requirement_choice,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_staleness import (
    verify_stale_view,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.dialogue import Change, DialogueReview
from solution_architect_ai.application.models.inbound.first_design import StartDialogue
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalIndexItem,
    ProposalProgress,
    ProposalStatus,
    ProposalView,
    ProposalViewChoice,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ProposalQueries:
    def __init__(
        self,
        context: StoreContext[ProposalStore],
        preflight: ProposalPreflight,
        task: ArchitectureTaskContext[ArchitectureProposalReader],
        codec: ArchitectureCodec,
    ) -> None:
        self.context: StoreContext[ProposalStore] = context
        self.preflight: ProposalPreflight = preflight
        self.task: ArchitectureTaskContext[ArchitectureProposalReader] = task
        self.codec: ArchitectureCodec = codec

    async def choices(self, chat_id: UUID) -> ProposalChoices:
        store: ProposalStore
        async with self.context.open() as store:
            await store.chat(chat_id)
        base: VerifiedProposalBase = await self.preflight.load()
        refs: set[EntityRevision] = set(base.pins.requirement_refs)
        return ProposalChoices(
            analysis_digest=base.model.analysis.digest if base.model.analysis else None,
            base_version=base.pins.version,
            base_digest=base.pins.digest,
            base_head=base.pins.effective_base_head,
            observed_head=base.pins.observed_head,
            requirements=tuple(
                requirement_choice(base.model, item)
                for item in base.model.requirements
                if EntityRevision(item.id, item.revision) in refs
            ),
            views=tuple(
                ProposalViewChoice(id=item.id, name=item.name) for item in base.model.views
            ),
        )

    async def index(self) -> tuple[ProposalIndexItem, ...]:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.index()

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.messages(chat_id)

    async def progress(self, proposal_id: UUID) -> ProposalProgress:
        store: ProposalStore
        async with self.context.open() as store:
            return await store.progress(proposal_id)

    async def get(self, proposal_id: UUID) -> ProposalView:
        store: ProposalStore
        async with self.context.open() as store:
            record: ProposalRecord = await store.get(proposal_id)
        model: ArchitectureModel = await self.preflight.verify_record(record)
        view: ProposalView = await verify_stale_view(
            record.view, self.preflight, self.task, self.codec
        )
        view = await self._readiness(record, view)
        if (
            isinstance(record.command, StartDialogue)
            and record.command.connection_edit is None
            and view.status == ProposalStatus.READY
        ):
            reply: DialogueReview = DialogueReview.model_validate_json(record.response_json or "")
            if isinstance(reply.result, Change):
                view = view.model_copy(
                    update={
                        "dialogue_plan": review_plan(
                            dialogue_context(model, record.command, view.feedback), reply.result
                        )
                    }
                )
        return ProposalView.model_validate(
            view.model_dump()
            | {
                "applicability_review_available": view.status != ProposalStatus.STALE
                and review_available(record, model)
            }
        )

    async def _readiness(self, record: ProposalRecord, view: ProposalView) -> ProposalView:
        if view.discussion is not None and view.status == ProposalStatus.NEEDS_INPUT:
            try:
                await self.preflight.current_base(record)
            except ArchitectureFailure as error:
                # This is a read projection. Keep the stored clarification and its journal intact.
                return ProposalView.model_validate(
                    view.model_dump()
                    | {
                        "status": ProposalStatus.STALE,
                        "diagnostics": (*view.diagnostics, error.code),
                        "applicability_review_available": False,
                    }
                )
        if view.status == ProposalStatus.READY:
            try:
                current: VerifiedProposalBase = await self.preflight.current_base(record)
                view = current_readiness_view(record, current, self.codec)
            except ArchitectureFailure as error:
                view = view.with_status(
                    ProposalStatus.STALE, diagnostics=(*view.diagnostics, error.code)
                )
        return view
