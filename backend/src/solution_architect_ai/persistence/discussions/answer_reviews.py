from itertools import pairwise
from typing import Final
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import (
    Conflict,
    Missing,
    StoredDataCorrupt,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.chat.chat_context_builder import (
    complete_turn,
)
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    question_scope,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerAction,
    AnswerEvent,
    ApplyAnswer,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    ReplaceAssumption,
    ResolveAssumption,
)
from solution_architect_ai.application.models.inbound.discussion_models import (
    AssumptionSubject,
    QuestionSubject,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.domain.discussions import DiscussionState
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_commands import (
    ClarificationCommands,
)
from solution_architect_ai.persistence.clarifications.clarification_models import QuestionRow
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.clarifications.operation_log import (
    ClarificationOperationLog,
    command_digest,
)
from solution_architect_ai.persistence.discussions.models import AnswerReviewRow
from solution_architect_ai.persistence.discussions.store import SqlAlchemyDiscussionStore
from solution_architect_ai.persistence.documents.document_models import (
    DocumentRow,
    DocumentVersionRow,
)
from solution_architect_ai.persistence.models import ChatRow, MessageRow, RunRow, TaskRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import read_stored_json_value

_EVENT: Final[TypeAdapter[AnswerEvent]] = TypeAdapter(AnswerEvent)


def read_event(row: AnswerReviewRow) -> AnswerEvent:
    return read_stored_json_value(
        _EVENT, row.event_json, failure=StoredDataCorrupt("answer_review_corrupt")
    )


class SqlAnswerReviewStore:
    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor
        self.clarifications: SqlAlchemyClarificationStore = SqlAlchemyClarificationStore(
            session, actor
        )

    async def replay(self, chat_id: UUID, command: AnswerAction) -> AnswerEvent | None:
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
            "answer_review",
            command.operation_id,
            select(AnswerReviewRow.operation_id).where(
                AnswerReviewRow.operation_id == command.operation_id,
                AnswerReviewRow.chat_id != chat_id,
            ),
        )
        row: AnswerReviewRow | None = await self.session.scalar(
            select(AnswerReviewRow).where(AnswerReviewRow.operation_id == command.operation_id)
        )
        if row is not None:
            return self._replay_event(chat_id, command, row)
        if chat.state != DiscussionState.OPEN:
            raise Conflict("discussion_closed")
        if isinstance(command, ApplyAnswer):
            # Claim the ordinary clarification key before any run/question locks.
            # A form receipt without a corresponding review cannot be adopted by chat.
            await ClarificationOperationLog(self.session, self.actor).replay(
                command.operation_id, "review", chat_id, command
            )
        return None

    def _replay_event(
        self, chat_id: UUID, command: AnswerAction, row: AnswerReviewRow
    ) -> AnswerEvent:
        event: AnswerEvent = read_event(row)
        if event.author_id != self.actor.id:
            raise Missing("answer_operation")
        if row.digest != command_digest("answer_review", chat_id, command):
            raise Conflict("operation_payload_changed")
        return event

    async def context(self, chat_id: UUID, *, lock: bool = False) -> ReviewContext:
        binding: DiscussionBinding | None = await SqlAlchemyDiscussionStore(
            self.session, self.actor
        ).get(chat_id)
        if (
            binding is None
            or (binding.view.question is None and binding.view.assumption is None)
            or binding.pinned is None
        ):
            raise Missing("question_discussion")
        pinned: ClarificationView = binding.pinned
        if lock:
            # Document completion takes the task FOR UPDATE before publishing a version.
            # Hold SHARE before run/question/document locks and later task FK checks.
            await self.session.scalar(
                select(TaskRow).where(TaskRow.id == self.actor.task_id).with_for_update(read=True)
            )
            target: ClarificationQuestion = pinned.questions[0]
            await ClarificationCommands(self.clarifications).lock_question_runs(
                target.id,
                target.revision,
                pinned.run_id,
                require_resumable=False,
                related_revisions=tuple((q.id, q.revision) for q in pinned.questions[1:]),
            )
            await self.clarifications.run(pinned.run_id, lock=True)

        current: bool = await self._current(binding, pinned, lock=lock)
        rows: list[AnswerReviewRow] = list(
            await self.session.scalars(
                select(AnswerReviewRow)
                .where(AnswerReviewRow.chat_id == chat_id)
                .order_by(AnswerReviewRow.version)
            )
        )
        return ReviewContext(
            chat_id,
            pinned,
            binding.sources,
            current,
            await self._messages(chat_id),
            tuple(read_event(row) for row in rows),
        )

    async def _current(
        self, binding: DiscussionBinding, pinned: ClarificationView, *, lock: bool
    ) -> bool:
        subject: QuestionSubject | AssumptionSubject | None = (
            binding.view.question or binding.view.assumption
        )
        if subject is None:
            return False
        target: ClarificationQuestion = pinned.questions[0]
        # SHARE protects the current revision against updates while remaining compatible
        # with the manual answer's FK KEY SHARE on the question identity.
        identity: QuestionRow | None = await self.session.scalar(
            select(QuestionRow).where(QuestionRow.id == target.id).with_for_update(read=True)
            if lock
            else select(QuestionRow).where(QuestionRow.id == target.id)
        )
        if identity is None or (identity.task_id, identity.history_id, identity.revision) != (
            self.actor.task_id,
            pinned.history_id,
            target.revision,
        ):
            return False
        if lock:
            await self.clarifications.question(pinned.run_id, target.id, lock=True)
        try:
            current: ClarificationView = question_scope(
                subject, await self.clarifications.get(pinned.run_id)
            )
        except (Conflict, Missing):
            return False
        if current != pinned:
            return False
        source: SourceRef
        for source in sorted(binding.sources, key=lambda s: str(s.file_id)):
            if not await self._latest(source, lock=lock):
                return False
        return True

    async def _latest(self, source: SourceRef, *, lock: bool) -> bool:
        if source.file_id is None:
            return False
        if lock:
            await self.session.get(DocumentRow, source.file_id, with_for_update=True)
        latest: DocumentVersionRow | None = await self.session.scalar(
            select(DocumentVersionRow)
            .where(
                DocumentVersionRow.task_id == self.actor.task_id,
                DocumentVersionRow.file_id == source.file_id,
            )
            .order_by(DocumentVersionRow.uploaded_at.desc(), DocumentVersionRow.version_id)
            .limit(1)
        )
        return (
            latest is not None
            and latest.version_id == source.version_id
            and latest.sha256 == source.sha256
        )

    async def _messages(self, chat_id: UUID) -> list[MessageView]:
        rows: list[MessageRow] = list(
            await self.session.scalars(
                select(MessageRow)
                .where(MessageRow.chat_id == chat_id)
                .order_by(MessageRow.position)
            )
        )
        if not rows or rows[-1].role != MessageRole.ASSISTANT or rows[-1].incomplete:
            return []
        completed: set[UUID] = set(
            await self.session.scalars(
                select(RunRow.assistant_message_id).where(
                    RunRow.chat_id == chat_id, RunRow.status == RunStatus.COMPLETED
                )
            )
        )
        if rows[-1].id not in completed:
            return []
        messages: list[MessageView] = [MessageView.model_validate(row) for row in rows]
        return [
            m
            for user, reply in pairwise(messages)
            if reply.id in completed and complete_turn(user, reply)
            for m in (user, reply)
        ]

    async def answer(
        self, run_id: UUID, question_id: UUID, command: AnswerClarification
    ) -> DecisionResult:
        await self.clarifications.preflight_answer(run_id, question_id, command)
        return await self.clarifications.answer(run_id, question_id, command)

    async def replace(self, decision_id: UUID, command: ReplaceAssumption) -> DecisionResult:
        return await ClarificationCommands(self.clarifications).replace(decision_id, command)

    async def resolve(self, decision_id: UUID, command: ResolveAssumption) -> DecisionResult:
        return await self.clarifications.resolve(decision_id, command)

    def append(self, chat_id: UUID, command: AnswerAction, event: AnswerEvent) -> None:
        self.session.add(
            AnswerReviewRow(
                chat_id=chat_id,
                operation_id=command.operation_id,
                version=event.version,
                digest=command_digest("answer_review", chat_id, command),
                event_json=event.model_dump_json(),
            )
        )
