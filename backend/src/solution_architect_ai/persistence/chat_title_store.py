from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Result, Row, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from solution_architect_ai.application.models.outbound.chat_title_models import TitleConversation
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.runs import ACTIVE_STATUSES, RunStatus, transition
from solution_architect_ai.persistence.models import ChatRow, MessageRow, RunRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID


class SqlAlchemyChatTitleStore:
    def __init__(self, session: AsyncSession, *, task_id: UUID = DEFAULT_TASK_ID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def claim_title(self) -> TitleConversation | None:
        claimed_at: datetime = datetime.now(UTC)
        # A lost completion write or stopped process must not leave a permanent running task.
        await self.session.execute(
            update(ChatRow)
            .where(
                ChatRow.task_id == self.task_id,
                ChatRow.title_generation_status == RunStatus.RUNNING,
                ChatRow.title_claimed_at < claimed_at - timedelta(seconds=30),
            )
            .values(
                title_generation_status=transition(RunStatus.RUNNING, RunStatus.FAILED),
                title_claimed_at=None,
                title_revision=ChatRow.title_revision + 1,
            )
        )
        active: bool | None = await self.session.scalar(
            select(
                select(RunRow.id)
                .join(ChatRow)
                .where(ChatRow.task_id == self.task_id, RunRow.status.in_(ACTIVE_STATUSES))
                .exists()
            )
        )
        if active:
            return None
        # Each chat gets one attempt. SKIP LOCKED prevents duplicate model calls across dispatchers.
        row: ChatRow | None = await self.session.scalar(
            select(ChatRow)
            .where(
                ChatRow.task_id == self.task_id,
                ChatRow.title_generation_status == RunStatus.QUEUED,
                select(RunRow.id)
                .where(RunRow.chat_id == ChatRow.id, RunRow.status == RunStatus.COMPLETED)
                .exists(),
            )
            .order_by(ChatRow.created_at, ChatRow.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if row is None:
            return None
        user: type[MessageRow] = aliased(MessageRow)
        answer: type[MessageRow] = aliased(MessageRow)
        pair: Result[str, str] = await self.session.execute(
            select(user.content, answer.content)
            .select_from(RunRow)
            .join(answer, answer.id == RunRow.assistant_message_id)
            .join(user, (user.chat_id == RunRow.chat_id) & (user.position == answer.position - 1))
            .where(
                RunRow.chat_id == row.id,
                RunRow.status == RunStatus.COMPLETED,
                user.role == MessageRole.USER,
            )
            .order_by(answer.position)
            .limit(1)
        )
        text: Row[str, str] | None = pair.one_or_none()
        if text is None:
            return None
        row.title_generation_status = transition(RunStatus.QUEUED, RunStatus.RUNNING)
        row.title_revision += 1
        row.title_claimed_at = claimed_at
        return TitleConversation(row.id, text[0], text[1])

    async def finish_title(self, chat_id: UUID, title: str | None) -> None:
        row: ChatRow | None = await self.session.scalar(
            select(ChatRow)
            .where(
                ChatRow.id == chat_id,
                ChatRow.task_id == self.task_id,
                ChatRow.title_generation_status == RunStatus.RUNNING,
            )
            .with_for_update()
        )
        if row is None:
            return
        if title is not None:
            row.title = title
        row.title_generation_status = transition(
            RunStatus.RUNNING, RunStatus.COMPLETED if title is not None else RunStatus.FAILED
        )
        row.title_revision += 1
        row.title_claimed_at = None
