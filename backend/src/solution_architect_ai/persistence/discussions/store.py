from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import (
    Conflict,
    Missing,
    StoredDataCorrupt,
)
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.discussion_models import (
    AssumptionSubject,
    CreateDiscussion,
    QuestionSubject,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.persistence.discussions.models import (
    DiscussionOperationRow,
    DiscussionRow,
)
from solution_architect_ai.persistence.documents.document_models import DocumentVersionRow
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.models import ChatRow, TaskRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.queries import chat_view
from solution_architect_ai.persistence.stored_data import read_stored_json
from solution_architect_ai.persistence.tasks.store import SqlAlchemyTaskStore


class SqlAlchemyDiscussionStore:
    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def authorize_question(self) -> None:
        if self.actor.workspace_id is None:
            raise Missing("task")
        await SqlAlchemyTaskStore(self.session, actor=self.actor).resolve_task(
            self.actor.task_id, self.actor.id, self.actor.workspace_id
        )

    async def analysis(self, run_id: UUID) -> ExtractionView:
        row: ExtractionRow | None = await self.session.scalar(
            select(ExtractionRow).where(
                ExtractionRow.id == run_id, ExtractionRow.task_id == self.actor.task_id
            )
        )
        if row is None:
            raise Missing("analysis")
        return read_stored_json(
            ExtractionView,
            row.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )

    async def check_version(self, version_id: UUID) -> None:
        row: DocumentVersionRow | None = await self.session.scalar(
            select(DocumentVersionRow).where(
                DocumentVersionRow.version_id == version_id,
                DocumentVersionRow.task_id == self.actor.task_id,
            )
        )
        if row is None:
            raise Missing("source_version")

    async def replay(self, command: CreateDiscussion) -> ChatView | None:
        if isinstance(command.subject, (QuestionSubject, AssumptionSubject)):
            await self.authorize_question()
        row: DiscussionOperationRow | None = await self.session.get(
            DiscussionOperationRow, (self.actor.task_id, command.operation_id)
        )
        if row is None:
            return None
        if row.author_id != self.actor.id:
            raise Missing("discussion_operation")
        if (
            read_stored_json(
                CreateDiscussion,
                row.command_json,
                failure=StoredDataCorrupt("stored_data_corrupt"),
            )
            != command
        ):
            raise Conflict("operation_payload_changed")
        return read_stored_json(
            ChatView, row.result_json, failure=StoredDataCorrupt("stored_data_corrupt")
        )

    async def operation(self, operation_id: UUID) -> ChatView:
        row: DiscussionOperationRow | None = await self.session.get(
            DiscussionOperationRow, (self.actor.task_id, operation_id)
        )
        if row is None or row.author_id != self.actor.id:
            raise Missing("discussion_operation")
        if isinstance(
            read_stored_json(
                CreateDiscussion,
                row.command_json,
                failure=StoredDataCorrupt("stored_data_corrupt"),
            ).subject,
            (QuestionSubject, AssumptionSubject),
        ):
            await self.authorize_question()
        return read_stored_json(
            ChatView, row.result_json, failure=StoredDataCorrupt("stored_data_corrupt")
        )

    async def create(self, command: CreateDiscussion, binding: DiscussionBinding) -> ChatView:
        if not self.actor.can_write:
            raise PermissionDenied("permission_denied")
        # Serialize operation replay and insertion in one transaction, including a lost response.
        task: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(TaskRow.id == self.actor.task_id).with_for_update()
        )
        if task is None:
            raise Missing("task")
        replay: ChatView | None = await self.replay(command)
        if replay is not None:
            return replay
        await guard_operation_scope(
            self.session,
            "discussion",
            command.operation_id,
            select(DiscussionOperationRow.operation_id).where(
                DiscussionOperationRow.operation_id == command.operation_id,
                DiscussionOperationRow.task_id != self.actor.task_id,
            ),
        )
        chat: ChatRow = ChatRow(
            id=binding.view.chat_id, task_id=self.actor.task_id, title=binding.view.title[:120]
        )
        self.session.add(chat)
        await self.session.flush()
        result: ChatView = chat_view(chat, discussion_kind=binding.view.kind)
        self.session.add(DiscussionRow(chat_id=chat.id, binding_json=binding.model_dump_json()))
        self.session.add(
            DiscussionOperationRow(
                task_id=self.actor.task_id,
                operation_id=command.operation_id,
                author_id=self.actor.id,
                command_json=command.model_dump_json(),
                result_json=result.model_dump_json(),
            )
        )
        await self.session.flush()
        return result

    async def get(self, chat_id: UUID) -> DiscussionBinding | None:
        chat: ChatRow | None = await self.session.scalar(
            select(ChatRow).where(ChatRow.id == chat_id, ChatRow.task_id == self.actor.task_id)
        )
        if chat is None:
            raise Missing("chat")
        row: DiscussionRow | None = await self.session.get(DiscussionRow, chat_id)
        binding: DiscussionBinding | None = (
            None
            if row is None
            else read_stored_json(
                DiscussionBinding,
                row.binding_json,
                failure=StoredDataCorrupt("stored_data_corrupt"),
            )
        )
        if binding is not None and binding.view.kind in {"question", "assumption"}:
            await self.authorize_question()
        return binding
