from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    read_draft,
)
from solution_architect_ai.application.internal.architecture.workspace.decision_memory import (
    OriginIndex,
    decision_entry,
    origin_index,
    recorded_decision,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryDetail,
    DecisionMemoryEntry,
    DecisionMemoryView,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureCatalogReader,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision


class DecisionMemoryService:
    def __init__(
        self,
        context: StoreContext[ArchitectureCatalogReader],
        codec: ArchitectureCodec,
        task_id: UUID,
    ) -> None:
        self._context: StoreContext[ArchitectureCatalogReader] = context
        self._codec: ArchitectureCodec = codec
        self._task_id: UUID = task_id

    async def get(self, version: int | None = None) -> DecisionMemoryView:
        return (await self.snapshot_with_basis(version))[0]

    async def snapshot_with_basis(
        self, version: int | None
    ) -> tuple[DecisionMemoryView, UUID | None]:
        draft: DraftView = await read_draft(self._context, self._codec, self._task_id, version)
        if draft.model is None or draft.canonical_json is None:
            raise ArchitectureFailure(
                "draft_not_restorable", "Decision snapshot cannot be resolved"
            )
        store: ArchitectureCatalogReader
        proposals: tuple[ProposalRecord, ...] = ()
        if draft.model.decisions:
            async with self._context.open() as store:
                proposals = await store.accepted_proposals()
        origins: OriginIndex = origin_index(proposals, draft.version, self._codec)
        entries: tuple[DecisionMemoryEntry, ...] = tuple(
            decision_entry(
                draft.model,
                decision,
                recorded_decision(decision, origins),
            )
            for decision in sorted(draft.model.decisions, key=lambda item: str(item.id))
        )
        return DecisionMemoryView(
            task_id=self._task_id,
            version=draft.version,
            model_digest=sha256(draft.canonical_json.encode()).hexdigest(),
            created_at=draft.created_at,
            decisions=entries,
            accepted_grounds=tuple(
                EntityRevision(entry.decision.id, entry.decision.revision)
                for entry in entries
                if entry.applicable
            ),
        ), draft.model.analysis.run_id if draft.model.analysis else None

    async def decision(self, decision_id: UUID, version: int | None = None) -> DecisionMemoryDetail:
        snapshot: DecisionMemoryView = await self.get(version)
        entry: DecisionMemoryEntry | None = next(
            (item for item in snapshot.decisions if item.decision.id == decision_id), None
        )
        if entry is None:
            raise Missing("decision")
        return DecisionMemoryDetail(
            task_id=snapshot.task_id,
            version=snapshot.version,
            model_digest=snapshot.model_digest,
            created_at=snapshot.created_at,
            entry=entry,
        )
