from collections.abc import Sequence
from datetime import datetime
from typing import Final
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import (
    DateTime,
    Nullable,
    Result,
    Row,
    ScalarResult,
    Select,
    String,
    case,
    cast,
    func,
    select,
    text,
    true,
    type_coerce,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.elements import Case
from sqlalchemy.sql.selectable import LateralFromClause

from solution_architect_ai.application.errors.chat_errors import (
    DiscussionStateConflict,
    Missing,
    StorageUnavailable,
    StoredDataCorrupt,
)
from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatSnapshot,
    ChatTitleState,
    ChatView,
    MessageView,
    Preferences,
    RunView,
)
from solution_architect_ai.application.models.outbound.chat_models import PendingRun
from solution_architect_ai.domain.discussions import (
    DiscussionConflict,
    DiscussionState,
    require_open_discussion,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.runs import ACTIVE_STATUSES, RunStatus
from solution_architect_ai.persistence.discussions.models import DiscussionRow
from solution_architect_ai.persistence.models import ChatRow, MessageRow, PreferenceRow, RunRow
from solution_architect_ai.persistence.schema import migration_heads
from solution_architect_ai.persistence.stored_data import read_stored_model, read_stored_value

DEFAULT_TASK_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")

_TITLE_WIRE_STATES: Final[dict[RunStatus | None, ChatTitleState]] = {
    None: "manual",
    RunStatus.QUEUED: "pending",
    RunStatus.RUNNING: "running",
    RunStatus.COMPLETED: "completed",
    RunStatus.FAILED: "failed",
}


def chat_view(
    row: ChatRow,
    *,
    discussion_kind: str | None = None,
    question: str | None = None,
    asked_at: datetime | None = None,
) -> ChatView:
    status: RunStatus | None = read_stored_value(
        TypeAdapter(RunStatus | None),
        row.title_generation_status,
        strict=False,
        failure=StoredDataCorrupt("stored_data_corrupt"),
    )
    state: ChatTitleState | None = _TITLE_WIRE_STATES.get(status)
    if state is None:
        raise StoredDataCorrupt("stored_data_corrupt")
    return read_stored_model(
        ChatView,
        {
            "id": row.id,
            "task_id": row.task_id,
            "title": row.title,
            "pinned": row.pinned,
            "title_state": state,
            "discussion_kind": discussion_kind,
            "title_revision": row.title_revision,
            "state": row.state,
            "state_revision": row.state_revision,
            "created_at": row.created_at,
            "last_question": (
                {
                    "text": question[:160] + "…" if len(question) > 160 else question,
                    "asked_at": asked_at,
                }
                if question and asked_at
                else None
            ),
        },
        failure=StoredDataCorrupt("stored_data_corrupt"),
    )


def run_view(row: RunRow, message: MessageRow) -> RunView:
    return read_stored_model(
        RunView,
        {
            "id": row.id,
            "chat_id": row.chat_id,
            "assistant_message_id": message.id,
            "status": row.status,
            "sequence": row.sequence,
            "content": message.content,
            "incomplete": row.incomplete,
            "error_code": row.error_code,
            "model": row.model,
            "source_check": row.source_check,
            "config_digest": row.config_digest,
            "created_at": row.created_at,
        },
        failure=StoredDataCorrupt("stored_data_corrupt"),
    )


def _latest_question() -> LateralFromClause:
    # Messages have an order, but no timestamp. Use the matching model run,
    # never the date of an unrelated diagram or the chat's creation date.
    user: type[MessageRow] = aliased(MessageRow)
    answer: type[MessageRow] = aliased(MessageRow)
    return (
        select(
            func.substr(user.content, 1, 161).label("preview"),
            RunRow.created_at.label("asked_at"),
        )
        .select_from(RunRow)
        .join(answer, answer.id == RunRow.assistant_message_id)
        .join(user, (user.chat_id == RunRow.chat_id) & (user.position == answer.position - 1))
        .where(
            RunRow.chat_id == ChatRow.id,
            answer.chat_id == ChatRow.id,
            user.role == MessageRole.USER,
        )
        .order_by(answer.position.desc())
        .limit(1)
        .correlate(ChatRow)
        .lateral()
    )


class Queries:
    def __init__(self, session: AsyncSession, *, task_id: UUID = DEFAULT_TASK_ID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    def _chat_views(self) -> Select[ChatRow, str | None, str | None, datetime | None]:
        # A corrupt binding must not abort the transaction before the worker can
        # report stored_data_corrupt when loading the full discussion.
        kind: Case[str] = case(
            (
                func.pg_input_is_valid(DiscussionRow.binding_json, "jsonb"),
                cast(DiscussionRow.binding_json, JSONB)["view"]["kind"].as_string(),
            )
        )
        latest: LateralFromClause = _latest_question()
        return (
            select(
                ChatRow,
                Nullable(kind),
                Nullable(type_coerce(latest.c.preview, String)),
                Nullable(type_coerce(latest.c.asked_at, DateTime(timezone=True))),
            )
            .select_from(ChatRow)
            .outerjoin(DiscussionRow, DiscussionRow.chat_id == ChatRow.id)
            .outerjoin(latest, true())
            .where(ChatRow.task_id == self.task_id)
        )

    async def list_chats(self) -> list[ChatView]:
        rows: Result[ChatRow, str | None, str | None, datetime | None] = await self.session.execute(
            self._chat_views().order_by(
                ChatRow.pinned.desc(), ChatRow.created_at.desc(), ChatRow.id
            )
        )
        return [
            chat_view(row, discussion_kind=kind, question=question, asked_at=asked_at)
            for row, kind, question, asked_at in rows
        ]

    async def get_chat(self, chat_id: UUID) -> ChatView:
        result: Result[
            ChatRow, str | None, str | None, datetime | None
        ] = await self.session.execute(self._chat_views().where(ChatRow.id == chat_id))
        pair: Row[ChatRow, str | None, str | None, datetime | None] | None = result.one_or_none()
        if pair is None:
            raise Missing("chat")
        return chat_view(pair[0], discussion_kind=pair[1], question=pair[2], asked_at=pair[3])

    async def chat_row(
        self, chat_id: UUID, *, lock: bool = False, require_open: bool = False
    ) -> ChatRow:
        """Load a persistence entity; writers lock the chat before allocating positions."""
        query: Select[ChatRow] = select(ChatRow).where(
            ChatRow.id == chat_id, ChatRow.task_id == self.task_id
        )
        row: ChatRow | None = await self.session.scalar(query.with_for_update() if lock else query)
        if row is None:
            raise Missing("chat")
        if require_open:
            try:
                require_open_discussion(DiscussionState(row.state))
            except DiscussionConflict as error:
                raise DiscussionStateConflict(error.reason) from error
        return row

    async def get_run(self, run_id: UUID) -> RunView:
        result: Result[RunRow, MessageRow] = await self.session.execute(
            select(RunRow, MessageRow)
            .join(MessageRow, MessageRow.id == RunRow.assistant_message_id)
            .join(ChatRow, ChatRow.id == RunRow.chat_id)
            .where(RunRow.id == run_id, ChatRow.task_id == self.task_id)
            .execution_options(populate_existing=True)
        )
        pair: Row[RunRow, MessageRow] | None = result.one_or_none()
        if pair is None:
            raise Missing("run")
        return run_view(*pair)

    async def snapshot(self, chat_id: UUID) -> ChatSnapshot:
        chat: ChatView = await self.get_chat(chat_id)
        result: Result[MessageRow, RunRow | None] = await self.session.execute(
            select(MessageRow, Nullable(RunRow))
            .outerjoin(RunRow, RunRow.assistant_message_id == MessageRow.id)
            .where(MessageRow.chat_id == chat_id)
            .order_by(MessageRow.position)
            .execution_options(populate_existing=True)
        )
        pairs: Sequence[Row[MessageRow, RunRow | None]] = result.all()
        return ChatSnapshot(
            chat=chat,
            messages=[
                read_stored_model(
                    MessageView, message, failure=StoredDataCorrupt("stored_data_corrupt")
                )
                for message, _ in pairs
            ],
            runs=[run_view(run, message) for message, run in pairs if run is not None],
        )

    async def pending(self) -> list[PendingRun]:
        result: Result[UUID, str, datetime] = await self.session.execute(
            select(RunRow.id, RunRow.status, RunRow.created_at)
            .join(ChatRow, ChatRow.id == RunRow.chat_id)
            .where(RunRow.status.in_(ACTIVE_STATUSES), ChatRow.task_id == self.task_id)
            .order_by(RunRow.created_at, RunRow.id)
        )
        return [
            read_stored_model(PendingRun, row, failure=StoredDataCorrupt("stored_data_corrupt"))
            for row in result
        ]

    async def preferences(self) -> Preferences:
        row: PreferenceRow | None = await self.session.get(PreferenceRow, 1)
        if row is None:
            raise Missing("preferences")
        return read_stored_model(Preferences, row, failure=StoredDataCorrupt("stored_data_corrupt"))

    async def ready(self) -> None:
        versions: ScalarResult[str] = await self.session.scalars(
            text("SELECT version_num FROM alembic_version")
        )
        if frozenset(versions) != migration_heads():
            raise StorageUnavailable("schema_not_current")
