from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.proposals.discussion_basis import (
    addendum_changed,
    require_addendum,
    require_addendum_decisions,
    require_analysis,
    require_anchor,
    require_refinement,
    require_sources,
    selected_decisions,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.brd_addendum_models import BrdAddendumView
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RequirementRefinement,
)
from solution_architect_ai.persistence.discussions.requirement_refinements import (
    SqlRequirementRefinementStore,
)
from solution_architect_ai.persistence.documents.brd_addendum_models import BrdAddendumRow
from solution_architect_ai.persistence.documents.brd_addendum_store import (
    SqlAlchemyBrdAddendumStore,
)
from solution_architect_ai.persistence.documents.document_models import DocumentVersionRow
from solution_architect_ai.persistence.stored_data import read_stored_json


class DiscussionBasisReader:
    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor
        self.refinements: SqlRequirementRefinementStore = SqlRequirementRefinementStore(
            session, actor
        )
        self.sources: list[SourceRef] = []
        self.versions: list[SourceVersion] = []

    async def read(
        self, chat_id: UUID, selection: DiscussionSelection, *, lock: bool
    ) -> DiscussionBasis:
        # The caller locks the chat first. PR-C then locks Task SHARE and all task runs
        # by UUID before reading question revisions. All linked checks share those locks.
        try:
            approved: RequirementRefinement = await self._approved(chat_id, selection, lock=lock)
            addendum: BrdAddendumView | None = await self._addendum(selection, approved)
        except Missing:
            raise ArchitectureFailure(
                "proposal_analysis_changed", "Основание обсуждения больше недоступно"
            ) from None
        require_sources(self.sources, self.versions, await self._latest_versions())
        return DiscussionBasis(
            selection=selection,
            refinement=approved,
            decisions=selected_decisions(selection, approved.basis.analysis),
            addendum=addendum,
        )

    async def _approved(
        self, chat_id: UUID, selection: DiscussionSelection, *, lock: bool
    ) -> RequirementRefinement:
        scope: tuple[
            ClarificationView, UUID, list[SourceRef]
        ] = await self.refinements.current_scope(chat_id, lock=lock)
        approved: RequirementRefinement = require_refinement(
            selection,
            await self.refinements.latest(scope[0].run_id, scope[1]),
            self.actor.task_id,
            chat_id,
        )
        self._check_scope(approved, scope)
        await self._check_anchors(approved)
        return approved

    def _check_scope(
        self,
        approved: RequirementRefinement,
        scope: tuple[ClarificationView, UUID, list[SourceRef]],
    ) -> None:
        analysis: ClarificationView
        requirement_id: UUID
        sources: list[SourceRef]
        analysis, requirement_id, sources = scope
        if approved.basis.requirement_id != requirement_id:
            raise ArchitectureFailure("proposal_requirement_changed", "Изменилось требование")
        require_analysis(approved.basis.analysis, analysis)
        if not sources or sources != approved.basis.sources or not approved.basis.sources_current:
            raise ArchitectureFailure("proposal_source_changed", "Изменились источники уточнения")
        self.sources.extend(sources)
        self.sources.extend(source for q in analysis.questions for source in q.sources)
        self.versions.extend(pin for d in analysis.decisions for pin in d.source_versions)

    async def _check_anchors(self, approved: RequirementRefinement) -> None:
        # Only explicitly approved anchors are dependencies. Never adopt a later neighbour.
        for anchor in approved.basis.related_refinements:
            related: RequirementRefinement = require_anchor(
                anchor,
                await self.refinements.latest(anchor.run_id, anchor.requirement_id),
                self.actor.task_id,
            )
            self._check_scope(related, await self.refinements.current_scope(related.chat_id))

    async def _addendum(
        self, selection: DiscussionSelection, approved: RequirementRefinement
    ) -> BrdAddendumView | None:
        if selection.addendum_id is None:
            return None
        row: BrdAddendumRow | None = await self.session.scalar(
            select(BrdAddendumRow).where(
                BrdAddendumRow.task_id == self.actor.task_id,
                BrdAddendumRow.id == selection.addendum_id,
                BrdAddendumRow.installed.is_(True),
            )
        )
        if row is None:
            raise addendum_changed()
        saved: BrdAddendumView = read_stored_json(
            BrdAddendumView, row.snapshot_json, failure=addendum_changed()
        )
        if (
            row.source_version_id != saved.source_version_id
            or row.operation_id != saved.operation_id
        ):
            raise addendum_changed()
        require_addendum(selection, approved, saved)
        for item in saved.refinements:
            other: RequirementRefinement = item.refinement
            if other == approved:
                continue
            if other != await self.refinements.latest(
                other.basis.analysis.run_id, other.basis.requirement_id
            ):
                raise addendum_changed()
            self._check_scope(other, await self.refinements.current_scope(other.chat_id))
            await self._check_anchors(other)
        if saved.basis:
            store: SqlAlchemyBrdAddendumStore = SqlAlchemyBrdAddendumStore(
                self.session, actor=self.actor
            )
            require_addendum_decisions(saved, await store.list_basis())
            self.sources.extend(
                source for basis in saved.basis for source in basis.question.sources
            )
            self.versions.extend(
                pin for basis in saved.basis for pin in basis.decision.source_versions
            )
        return saved

    async def _latest_versions(self) -> dict[UUID, tuple[UUID, str]]:
        ids: set[UUID] = {s.version_id for s in self.sources if s.version_id is not None}
        ids.update(pin.version_id for pin in self.versions)
        documents: Select[UUID] = select(DocumentVersionRow.file_id).where(
            DocumentVersionRow.task_id == self.actor.task_id,
            DocumentVersionRow.version_id.in_(ids),
        )
        query: Select[DocumentVersionRow] = (
            select(DocumentVersionRow)
            .ext(distinct_on(DocumentVersionRow.file_id))
            .where(
                DocumentVersionRow.task_id == self.actor.task_id,
                DocumentVersionRow.file_id.in_(documents),
            )
            .order_by(
                DocumentVersionRow.file_id,
                DocumentVersionRow.uploaded_at.desc(),
                DocumentVersionRow.version_id,
            )
        )
        return {
            row.version_id: (row.file_id, row.sha256) for row in await self.session.scalars(query)
        }
