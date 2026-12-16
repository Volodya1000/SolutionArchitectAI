from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import (
    DiscussionStateConflict,
    Missing,
    StoredDataCorrupt,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.discussion.discussion_scope import (
    select_discussion_scope,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementAction,
    RefinementAnchor,
    RefinementBasis,
    RefinementEvent,
    RequirementRefinement,
)
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.domain.discussions import DiscussionState
from solution_architect_ai.persistence.clarifications.clarification_commands import (
    ClarificationCommands,
)
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.clarifications.operation_log import command_digest
from solution_architect_ai.persistence.discussions.answer_reviews import SqlAnswerReviewStore
from solution_architect_ai.persistence.discussions.requirement_refinement_models import (
    RequirementRefinementReviewRow,
    RequirementRefinementRow,
)
from solution_architect_ai.persistence.discussions.store import SqlAlchemyDiscussionStore
from solution_architect_ai.persistence.documents.document_models import DocumentVersionRow
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.models import ChatRow, TaskRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import read_stored_json


def refinement_view(row: RequirementRefinementRow) -> RequirementRefinement:
    return read_stored_json(
        RequirementRefinement, row.snapshot_json, failure=StoredDataCorrupt("refinement_corrupt")
    )


class SqlRequirementRefinementStore:
    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def replay(self, chat_id: UUID, command: RefinementAction) -> RefinementEvent | None:
        await SqlAlchemyDiscussionStore(self.session, self.actor).authorize_question()
        chat: ChatRow | None = await self.session.scalar(
            select(ChatRow)
            .where(ChatRow.id == chat_id, ChatRow.task_id == self.actor.task_id)
            .with_for_update()
        )
        if chat is None:
            raise Missing("chat")
        await guard_operation_scope(
            self.session,
            "requirement-refinement",
            command.operation_id,
            select(RequirementRefinementReviewRow.operation_id).where(
                RequirementRefinementReviewRow.operation_id == command.operation_id,
                RequirementRefinementReviewRow.chat_id != chat_id,
            ),
        )
        row: RequirementRefinementReviewRow | None = await self.session.scalar(
            select(RequirementRefinementReviewRow).where(
                RequirementRefinementReviewRow.operation_id == command.operation_id
            )
        )
        if row is not None:
            return self._replay_event(chat_id, command, row)
        if chat.state != DiscussionState.OPEN:
            raise DiscussionStateConflict("discussion_closed")
        return None

    def _replay_event(
        self, chat_id: UUID, command: RefinementAction, row: RequirementRefinementReviewRow
    ) -> RefinementEvent:
        event: RefinementEvent = read_stored_json(
            RefinementEvent, row.event_json, failure=StoredDataCorrupt("refinement_corrupt")
        )
        if event.author_id != self.actor.id:
            raise Missing("refinement_operation")
        if row.digest != command_digest("requirement-refinement", chat_id, command):
            raise DiscussionStateConflict("operation_payload_changed")
        return event

    async def current_scope(
        self, chat_id: UUID, *, lock: bool = False
    ) -> tuple[ClarificationView, UUID, list[SourceRef]]:
        discussion: SqlAlchemyDiscussionStore = SqlAlchemyDiscussionStore(self.session, self.actor)
        await discussion.authorize_question()
        binding: DiscussionBinding | None = await discussion.get(chat_id)
        if (
            binding is None
            or binding.view.kind != "requirement"
            or binding.view.analysis_id is None
            or binding.view.requirement_id is None
        ):
            raise Missing("requirement_discussion")
        clarifications: SqlAlchemyClarificationStore = SqlAlchemyClarificationStore(
            self.session, self.actor
        )
        if lock:
            await self._lock_scope(binding, binding.view.analysis_id)
        await clarifications.run(binding.view.analysis_id, lock=lock)
        state: ClarificationView = select_discussion_scope(
            binding, await clarifications.get(binding.view.analysis_id)
        )
        return state, binding.view.requirement_id, binding.sources

    async def basis(self, chat_id: UUID, *, lock: bool = False) -> RefinementBasis:
        state: ClarificationView
        requirement_id: UUID
        sources: list[SourceRef]
        state, requirement_id, sources = await self.current_scope(chat_id, lock=lock)
        previous: RequirementRefinement | None = await self.latest(state.run_id, requirement_id)
        return RefinementBasis(
            analysis=state,
            requirement_id=requirement_id,
            sources=sources,
            previous_id=previous.id if previous else None,
            previous_text=previous.content.text
            if previous
            else state.requirements[0].normalized_text,
            sources_current=await self._sources_current(sources),
            related_refinements=await self._related(state.run_id, requirement_id, sources),
        )

    async def _lock_scope(self, binding: DiscussionBinding, run_id: UUID) -> None:
        await self.session.scalar(
            select(TaskRow).where(TaskRow.id == self.actor.task_id).with_for_update(read=True)
        )
        await self.session.scalars(
            select(ExtractionRow)
            .where(ExtractionRow.task_id == self.actor.task_id)
            .order_by(ExtractionRow.id)
            .with_for_update()
        )
        clarifications: SqlAlchemyClarificationStore = SqlAlchemyClarificationStore(
            self.session, self.actor
        )
        scope: ClarificationView = select_discussion_scope(
            binding, await clarifications.get(run_id)
        )
        if not scope.questions:
            return
        target: ClarificationQuestion = scope.questions[0]
        await ClarificationCommands(clarifications).lock_question_runs(
            target.id,
            target.revision,
            scope.run_id,
            require_resumable=False,
            related_revisions=tuple(
                (question.id, question.revision) for question in scope.questions[1:]
            ),
        )

    async def _sources_current(self, sources: list[SourceRef]) -> bool:
        for source in sources:
            latest: DocumentVersionRow | None = await self.session.scalar(
                select(DocumentVersionRow)
                .where(
                    DocumentVersionRow.task_id == self.actor.task_id,
                    DocumentVersionRow.file_id == source.file_id,
                )
                .order_by(DocumentVersionRow.uploaded_at.desc(), DocumentVersionRow.version_id)
                .limit(1)
            )
            if latest is None or (latest.version_id, latest.sha256) != (
                source.version_id,
                source.sha256,
            ):
                return False
        return True

    async def _related(
        self, run_id: UUID, requirement_id: UUID, sources: list[SourceRef]
    ) -> list[RefinementAnchor]:
        versions: set[UUID | None] = {source.version_id for source in sources}
        rows: list[RequirementRefinementRow] = list(
            await self.session.scalars(
                select(RequirementRefinementRow)
                .where(RequirementRefinementRow.task_id == self.actor.task_id)
                .order_by(RequirementRefinementRow.revision)
            )
        )
        latest: dict[tuple[UUID, UUID], RequirementRefinement] = {}
        for row in rows:
            latest[(row.run_id, row.requirement_id)] = refinement_view(row)
        anchors: list[RefinementAnchor] = []
        for key, refinement in latest.items():
            if key == (run_id, requirement_id):
                continue
            anchor: RefinementAnchor | None = await self._anchor(refinement, versions)
            if anchor is not None:
                anchors.append(anchor)
        return sorted(anchors, key=lambda anchor: str(anchor.id))

    async def _anchor(
        self, refinement: RequirementRefinement, versions: set[UUID | None]
    ) -> RefinementAnchor | None:
        if not any(source.version_id in versions for source in refinement.basis.sources):
            return None
        if not await self._sources_current(refinement.basis.sources):
            return None
        binding: DiscussionBinding | None = await SqlAlchemyDiscussionStore(
            self.session, self.actor
        ).get(refinement.chat_id)
        if binding is None:
            return None
        state: ClarificationView = select_discussion_scope(
            binding,
            await SqlAlchemyClarificationStore(self.session, self.actor).get(
                refinement.basis.analysis.run_id
            ),
        )
        if state != refinement.basis.analysis:
            return None
        return RefinementAnchor(
            id=refinement.id,
            run_id=refinement.basis.analysis.run_id,
            requirement_id=refinement.basis.requirement_id,
            revision=refinement.revision,
            content=refinement.content,
            source_versions=refinement.basis.sources,
        )

    async def list_current(self, run_id: UUID) -> list[RequirementRefinement]:
        await SqlAlchemyDiscussionStore(self.session, self.actor).authorize_question()
        await SqlAlchemyDiscussionStore(self.session, self.actor).analysis(run_id)
        rows: list[RequirementRefinementRow] = list(
            await self.session.scalars(
                select(RequirementRefinementRow)
                .where(
                    RequirementRefinementRow.task_id == self.actor.task_id,
                    RequirementRefinementRow.run_id == run_id,
                )
                .order_by(
                    RequirementRefinementRow.requirement_id, RequirementRefinementRow.revision
                )
            )
        )
        latest: dict[UUID, RequirementRefinement] = {}
        for row in rows:
            latest[row.requirement_id] = refinement_view(row)
        return list(latest.values())

    async def latest(self, run_id: UUID, requirement_id: UUID) -> RequirementRefinement | None:
        await SqlAlchemyDiscussionStore(self.session, self.actor).authorize_question()
        await SqlAlchemyDiscussionStore(self.session, self.actor).analysis(run_id)
        row: RequirementRefinementRow | None = await self.session.scalar(
            select(RequirementRefinementRow)
            .where(
                RequirementRefinementRow.task_id == self.actor.task_id,
                RequirementRefinementRow.run_id == run_id,
                RequirementRefinementRow.requirement_id == requirement_id,
            )
            .order_by(RequirementRefinementRow.revision.desc())
            .limit(1)
        )
        return refinement_view(row) if row is not None else None

    async def messages(self, chat_id: UUID) -> list[MessageView]:
        return await SqlAnswerReviewStore(self.session, self.actor).messages(chat_id)

    async def history(self, run_id: UUID, requirement_id: UUID) -> list[RefinementEvent]:
        await SqlAlchemyDiscussionStore(self.session, self.actor).analysis(run_id)
        events: list[RefinementEvent] = [
            read_stored_json(
                RefinementEvent, row.event_json, failure=StoredDataCorrupt("refinement_corrupt")
            )
            for row in await self.session.scalars(
                select(RequirementRefinementReviewRow)
                .join(ChatRow, ChatRow.id == RequirementRefinementReviewRow.chat_id)
                .where(ChatRow.task_id == self.actor.task_id)
            )
        ]
        return sorted(
            (
                event
                for event in events
                if event.basis.analysis.run_id == run_id
                and event.basis.requirement_id == requirement_id
            ),
            key=lambda event: event.created_at,
        )

    async def events(self, chat_id: UUID) -> list[RefinementEvent]:
        await SqlAlchemyDiscussionStore(self.session, self.actor).get(chat_id)
        return [
            read_stored_json(
                RefinementEvent, row.event_json, failure=StoredDataCorrupt("refinement_corrupt")
            )
            for row in await self.session.scalars(
                select(RequirementRefinementReviewRow)
                .where(RequirementRefinementReviewRow.chat_id == chat_id)
                .order_by(RequirementRefinementReviewRow.version)
            )
        ]

    async def append(
        self, chat_id: UUID, command: RefinementAction, event: RefinementEvent
    ) -> None:
        self.session.add(
            RequirementRefinementReviewRow(
                chat_id=chat_id,
                version=event.version,
                operation_id=command.operation_id,
                digest=command_digest("requirement-refinement", chat_id, command),
                event_json=event.model_dump_json(),
            )
        )
        if event.receipt is not None:
            receipt: RequirementRefinement = event.receipt
            self.session.add(
                RequirementRefinementRow(
                    id=receipt.id,
                    task_id=self.actor.task_id,
                    run_id=receipt.basis.analysis.run_id,
                    requirement_id=receipt.basis.requirement_id,
                    revision=receipt.revision,
                    snapshot_json=receipt.model_dump_json(),
                )
            )
        await self.session.flush()
