from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.proposal_lifecycle import (
    require_transition,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.models import Base, MessageRow, WorkspaceRepositoryRow
from solution_architect_ai.persistence.queries import Queries


class ProposalRow(Base):
    __tablename__: str = "architecture_proposals"
    id: Mapped[UUID] = mapped_column(ForeignKey("messages.id"), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("architecture_proposals.id"))
    command_json: Mapped[str]
    base_json: Mapped[str]
    pins_json: Mapped[str]
    context_json: Mapped[str]
    profile_json: Mapped[str]
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    view_json: Mapped[str]
    state: Mapped[str] = mapped_column(index=True)
    candidate_json: Mapped[str | None]
    response_json: Mapped[str | None]


class ProposalCommandRow(Base):
    __tablename__: str = "architecture_proposal_commands"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("workspace_id", "operation_id"),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    proposal_id: Mapped[UUID] = mapped_column(ForeignKey("architecture_proposals.id"))
    action: Mapped[str]
    payload_digest: Mapped[str]
    receipt_json: Mapped[str]


def proposal_record(row: ProposalRow) -> ProposalRecord:
    return ProposalRecord(
        ProposalView.model_validate_json(row.view_json),
        StartProposal.model_validate_json(row.command_json),
        row.base_json,
        row.pins_json,
        row.context_json,
        row.profile_json,
        row.deadline,
        row.candidate_json,
        row.response_json,
    )


class SqlAlchemyProposalStore:
    def __init__(self, session: AsyncSession, *, actor: ActorContext, workspace_id: UUID) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor
        self.workspace_id: UUID = workspace_id
        self.architecture: ArchitectureStore = SqlAlchemyArchitectureStore(session, actor=actor)

    async def lock_commands(self) -> None:
        ensure_can_write(self.actor)
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == self.workspace_id)
            .with_for_update()
        )

    async def chat(self, chat_id: UUID, *, lock: bool = False) -> None:
        if lock:
            ensure_can_write(self.actor)
        await Queries(self.session, task_id=self.actor.task_id).chat_row(chat_id, lock=lock)

    async def get(self, proposal_id: UUID, *, lock: bool = False) -> ProposalRecord:
        query = (
            select(ProposalRow)
            .where(
                ProposalRow.id == proposal_id,
                ProposalRow.task_id == self.actor.task_id,
                ProposalRow.workspace_id == self.workspace_id,
            )
            .execution_options(populate_existing=True)
        )
        row: ProposalRow | None = await self.session.scalar(
            query.with_for_update() if lock else query
        )
        if row is None:
            raise Missing("proposal")
        await self.chat(row.chat_id)
        return proposal_record(row)

    async def replay(self, operation_id: UUID, digest: str) -> ProposalView | None:
        row: ProposalCommandRow | None = await self.session.get(
            ProposalCommandRow, (self.workspace_id, operation_id)
        )
        if row is None:
            return None
        record: ProposalRecord = await self.get(row.proposal_id)
        if row.payload_digest != digest:
            raise ArchitectureFailure(
                "proposal_operation_conflict", "Параметры ключа команды изменились"
            )
        return (
            record.view
            if row.action == "start"
            else ProposalView.model_validate_json(row.receipt_json)
        )

    async def claim(self, record: ProposalRecord, digest: str) -> tuple[ProposalView, bool]:
        ensure_can_write(self.actor)
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == self.workspace_id)
            .with_for_update()
        )
        await self.chat(record.view.chat_id, lock=True)
        replay: ProposalView | None = await self.replay(record.command.operation_id, digest)
        if replay is not None:
            return replay, False
        if record.command.parent_proposal_id is not None:
            parent: ProposalRecord = await self.get(record.command.parent_proposal_id, lock=True)
            if (
                parent.view.chat_id != record.view.chat_id
                or parent.command.requirement_id != record.command.requirement_id
            ):
                raise Missing("parent_proposal")
            state: str = require_transition(parent.view.status, "revise")
            await self._update_view(parent.view.model_copy(update={"status": state}))
        last: int | None = await self.session.scalar(
            select(func.max(MessageRow.position)).where(MessageRow.chat_id == record.view.chat_id)
        )
        self.session.add(
            MessageRow(
                id=record.view.message_id,
                chat_id=record.view.chat_id,
                role="assistant",
                content="Предложение изменения архитектуры",
                position=(last or 0) + 1,
                incomplete=False,
            )
        )
        await self.session.flush()
        self.session.add(
            ProposalRow(
                id=record.view.proposal_id,
                workspace_id=self.workspace_id,
                task_id=record.view.task_id,
                chat_id=record.view.chat_id,
                parent_id=record.command.parent_proposal_id,
                command_json=record.command.model_dump_json(),
                base_json=record.base_json,
                pins_json=record.pins_json,
                context_json=record.context_json,
                profile_json=record.profile_json,
                deadline=record.deadline,
                view_json=record.view.model_dump_json(),
                state=record.view.status,
                candidate_json=None,
                response_json=None,
            )
        )
        await self.session.flush()
        await self._receipt(record.view, record.command.operation_id, digest, "start")
        return record.view, True

    async def _update_view(self, view: ProposalView) -> ProposalRow:
        row: ProposalRow | None = await self.session.get(ProposalRow, view.proposal_id)
        if row is None:
            raise Missing("proposal")
        row.view_json = view.model_dump_json()
        row.state = view.status
        await self.session.flush()
        return row

    async def finish(self, record: ProposalRecord) -> bool:
        current: ProposalRecord = await self.get(record.view.proposal_id, lock=True)
        if current.view.status != "running":
            return False
        row: ProposalRow | None = await self.session.get(ProposalRow, record.view.proposal_id)
        if row is None:
            raise Missing("proposal")
        row.view_json = record.view.model_dump_json()
        row.state = record.view.status
        row.candidate_json = record.candidate_json
        row.response_json = record.response_json
        await self.session.flush()
        return True

    async def _receipt(
        self, view: ProposalView, operation_id: UUID, digest: str, action: str
    ) -> None:
        self.session.add(
            ProposalCommandRow(
                workspace_id=self.workspace_id,
                operation_id=operation_id,
                proposal_id=view.proposal_id,
                action=action,
                payload_digest=digest,
                receipt_json=view.model_dump_json(),
            )
        )
        await self.session.flush()

    async def decision(
        self, view: ProposalView, operation_id: UUID, digest: str, action: str
    ) -> None:
        ensure_can_write(self.actor)
        await self._update_view(view)
        await self._receipt(view, operation_id, digest, action)

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        await self.chat(chat_id)
        return tuple(
            await self.session.scalars(
                select(ProposalRow.id).where(
                    ProposalRow.task_id == self.actor.task_id,
                    ProposalRow.chat_id == chat_id,
                    ProposalRow.workspace_id == self.workspace_id,
                )
            )
        )

    async def recover(self) -> None:
        rows = await self.session.scalars(
            select(ProposalRow)
            .where(
                ProposalRow.workspace_id == self.workspace_id,
                ProposalRow.state == "running",
            )
            .with_for_update()
        )
        for row in rows:
            view: ProposalView = ProposalView.model_validate_json(row.view_json)
            row.state = "interrupted"
            row.view_json = view.model_copy(
                update={
                    "status": "interrupted",
                    "diagnostics": ("Выполнение прервано перезапуском. Запросите новый вариант.",),
                }
            ).model_dump_json()
