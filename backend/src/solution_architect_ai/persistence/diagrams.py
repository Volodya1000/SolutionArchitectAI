from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Result, UniqueConstraint, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramCommand,
    DiagramView,
    DraftDiagramSource,
    GitDiagramSource,
)
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.models import Base, MessageRow
from solution_architect_ai.persistence.queries import Queries


class DiagramRow(Base):
    __tablename__: str = "chat_diagrams"
    __table_args__: tuple[UniqueConstraint, ...] = (UniqueConstraint("chat_id", "operation_id"),)
    message_id: Mapped[UUID] = mapped_column(ForeignKey("messages.id"), primary_key=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"))
    operation_id: Mapped[UUID]
    command_json: Mapped[str]
    result_json: Mapped[str]
    svg: Mapped[str]


class SqlAlchemyDiagramStore:
    def __init__(self, session: AsyncSession) -> None:
        self.session: AsyncSession = session

    async def choices(self, task_id: UUID) -> tuple[DiagramChoice, ...]:
        drafts: Result[int, datetime, str] = await self.session.execute(
            select(
                ArchitectureRevisionRow.version,
                ArchitectureRevisionRow.created_at,
                func.encode(
                    func.sha256(func.convert_to(ArchitectureRevisionRow.canonical_json, "UTF8")),
                    "hex",
                ),
            )
            .where(
                ArchitectureRevisionRow.task_id == task_id,
                ArchitectureRevisionRow.canonical_json.is_not(None),
            )
            .order_by(ArchitectureRevisionRow.version.desc())
        )
        publications: Result[int | None, datetime, str | None] = await self.session.execute(
            select(
                ArchitectureOperationRow.draft_version,
                ArchitectureOperationRow.created_at,
                ArchitectureOperationRow.planned_sha,
            )
            .where(
                ArchitectureOperationRow.task_id == task_id,
                ArchitectureOperationRow.command_kind == "publish_draft",
                ArchitectureOperationRow.stage == "completed",
                ArchitectureOperationRow.outcome == "succeeded",
            )
            .order_by(ArchitectureOperationRow.created_at.desc())
        )
        return tuple(
            [
                DiagramChoice(
                    source=GitDiagramSource(sha=sha),
                    label=f"Публикация черновика №{version} · {created:%d.%m.%Y %H:%M} · {sha[:8]}",
                )
                for version, created, sha in publications
                if sha is not None
            ]
            + [
                DiagramChoice(
                    source=DraftDiagramSource(version=version, digest=digest),
                    label=f"Черновик №{version} · {created:%d.%m.%Y %H:%M}",
                )
                for version, created, digest in drafts
            ]
        )

    async def replay(
        self, task_id: UUID, chat_id: UUID, command: DiagramCommand
    ) -> DiagramView | None:
        await Queries(self.session, task_id=task_id).chat_row(chat_id)
        row: DiagramRow | None = await self.session.scalar(
            select(DiagramRow).where(
                DiagramRow.task_id == task_id,
                DiagramRow.chat_id == chat_id,
                DiagramRow.operation_id == command.operation_id,
            )
        )
        if row is None:
            return None
        if DiagramCommand.model_validate_json(row.command_json) != command:
            raise ArchitectureFailure(
                "diagram_operation_conflict", "Параметры сохранённого запроса отличаются"
            )
        return DiagramView.model_validate_json(row.result_json)

    async def save(
        self, chat_id: UUID, command: DiagramCommand, result: DiagramView, svg: str
    ) -> DiagramView:
        await Queries(self.session, task_id=result.task_id).chat_row(chat_id, lock=True)
        replay: DiagramView | None = await self.replay(result.task_id, chat_id, command)
        if replay is not None:
            return replay
        last: int | None = await self.session.scalar(
            select(func.max(MessageRow.position)).where(MessageRow.chat_id == chat_id)
        )
        self.session.add(
            MessageRow(
                id=result.message_id,
                chat_id=chat_id,
                role="assistant",
                content=f"Проекция модели: {result.revision_label}",
                position=(last or 0) + 1,
                incomplete=False,
            )
        )
        await self.session.flush()
        self.session.add(
            DiagramRow(
                message_id=result.message_id,
                task_id=result.task_id,
                chat_id=chat_id,
                operation_id=command.operation_id,
                command_json=command.model_dump_json(),
                result_json=result.model_dump_json(),
                svg=svg,
            )
        )
        await self.session.flush()
        return result

    async def get(self, task_id: UUID, message_id: UUID) -> tuple[DiagramView, str]:
        row: DiagramRow | None = await self.session.scalar(
            select(DiagramRow).where(
                DiagramRow.task_id == task_id,
                DiagramRow.message_id == message_id,
            )
        )
        if row is None:
            raise Missing("diagram")
        await Queries(self.session, task_id=task_id).chat_row(row.chat_id)
        return DiagramView.model_validate_json(row.result_json), row.svg

    async def list_messages(self, task_id: UUID, chat_id: UUID) -> tuple[UUID, ...]:
        await Queries(self.session, task_id=task_id).chat_row(chat_id)
        return tuple(
            await self.session.scalars(
                select(DiagramRow.message_id).where(
                    DiagramRow.task_id == task_id,
                    DiagramRow.chat_id == chat_id,
                )
            )
        )
