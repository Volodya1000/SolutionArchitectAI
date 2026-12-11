from uuid import UUID

from sqlalchemy import ForeignKey, ScalarResult, UniqueConstraint, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StoredDataCorrupt
from solution_architect_ai.application.models.inbound.sketch_models import SketchCommand, SketchView
from solution_architect_ai.persistence.models import Base, MessageRow
from solution_architect_ai.persistence.queries import Queries
from solution_architect_ai.persistence.stored_data import read_stored_json


class SketchRow(Base):
    __tablename__: str = "chat_sketches"
    __table_args__: tuple[UniqueConstraint, ...] = (UniqueConstraint("chat_id", "operation_id"),)
    id: Mapped[UUID] = mapped_column(ForeignKey("messages.id"), primary_key=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("chat_sketches.id"))
    operation_id: Mapped[UUID]
    command_json: Mapped[str]
    result_json: Mapped[str]
    svg: Mapped[str]


def sketch_view(row: SketchRow) -> SketchView:
    result: SketchView = read_stored_json(
        SketchView, row.result_json, failure=StoredDataCorrupt("stored_data_corrupt")
    )
    if (
        result.sketch_id,
        result.message_id,
        result.task_id,
        result.chat_id,
        result.parent_sketch_id,
    ) != (row.id, row.id, row.task_id, row.chat_id, row.parent_id):
        raise StoredDataCorrupt("stored_data_corrupt")
    return result


class SqlAlchemySketchStore:
    def __init__(self, session: AsyncSession, *, task_id: UUID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def replay(self, chat_id: UUID, command: SketchCommand) -> SketchView | None:
        queries: Queries = Queries(self.session, task_id=self.task_id)
        await queries.chat_row(chat_id)
        row: SketchRow | None = await self.session.scalar(
            select(SketchRow).where(
                SketchRow.task_id == self.task_id,
                SketchRow.chat_id == chat_id,
                SketchRow.operation_id == command.operation_id,
            )
        )
        if row is None:
            await queries.chat_row(chat_id, require_open=True)
            return None
        saved: SketchCommand = read_stored_json(
            SketchCommand, row.command_json, failure=StoredDataCorrupt("stored_data_corrupt")
        )
        if saved != command:
            raise ArchitectureFailure(
                "sketch_operation_conflict", "Параметры сохранённого запроса отличаются"
            )
        return sketch_view(row)

    async def get(self, sketch_id: UUID) -> tuple[SketchView, bytes]:
        row: SketchRow | None = await self.session.scalar(
            select(SketchRow).where(SketchRow.task_id == self.task_id, SketchRow.id == sketch_id)
        )
        if row is None:
            raise Missing("sketch")
        await Queries(self.session, task_id=self.task_id).chat_row(row.chat_id)
        result: SketchView = sketch_view(row)
        return result, row.svg.encode("utf-8")

    async def history(self, chat_id: UUID) -> tuple[SketchView, ...]:
        await Queries(self.session, task_id=self.task_id).chat_row(chat_id)
        rows: ScalarResult[SketchRow] = await self.session.scalars(
            select(SketchRow)
            .join(MessageRow, SketchRow.id == MessageRow.id)
            .where(SketchRow.task_id == self.task_id, SketchRow.chat_id == chat_id)
            .order_by(MessageRow.position)
        )
        return tuple(sketch_view(row) for row in rows)

    async def save(self, command: SketchCommand, result: SketchView, svg: bytes) -> SketchView:
        if result.task_id != self.task_id:
            raise Missing("sketch")
        queries: Queries = Queries(self.session, task_id=self.task_id)
        await queries.chat_row(result.chat_id, lock=True)
        replay: SketchView | None = await self.replay(result.chat_id, command)
        if replay is not None:
            return replay
        if command.parent_sketch_id is not None:
            parent: SketchView
            parent, _ = await self.get(command.parent_sketch_id)
            if (parent.chat_id, parent.source, parent.kind, parent.version + 1) != (
                result.chat_id,
                result.source,
                result.kind,
                result.version,
            ):
                raise ArchitectureFailure("sketch_parent_mismatch", "Родитель эскиза изменился")
        last: int | None = await self.session.scalar(
            select(func.max(MessageRow.position)).where(MessageRow.chat_id == result.chat_id)
        )
        self.session.add(
            MessageRow(
                id=result.message_id,
                chat_id=result.chat_id,
                role="assistant",
                content=f"Эскиз ИИ: {result.graph.title} · версия {result.version}",
                position=(last or 0) + 1,
                incomplete=False,
            )
        )
        await self.session.flush()
        self.session.add(
            SketchRow(
                id=result.sketch_id,
                task_id=self.task_id,
                chat_id=result.chat_id,
                parent_id=command.parent_sketch_id,
                operation_id=command.operation_id,
                command_json=command.model_dump_json(),
                result_json=result.model_dump_json(),
                svg=svg.decode("utf-8"),
            )
        )
        await self.session.flush()
        return result
