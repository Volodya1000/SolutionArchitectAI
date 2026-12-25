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
    PlantUMLProjection,
)
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramArtifact,
    DiagramSourceIdentity,
    GeneratedDiagram,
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
    def __init__(self, session: AsyncSession, *, task_id: UUID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def choices(self) -> tuple[DiagramChoice, ...]:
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
                ArchitectureRevisionRow.task_id == self.task_id,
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
                ArchitectureOperationRow.task_id == self.task_id,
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
                    label=f"Публикация черновика №{version} · {sha[:8]}",
                    created_at=created,
                )
                for version, created, sha in publications
                if sha is not None
            ]
            + [
                DiagramChoice(
                    source=DraftDiagramSource(version=version, digest=digest),
                    label=f"Черновик №{version}",
                    created_at=created,
                )
                for version, created, digest in drafts
            ]
        )

    async def replay(self, chat_id: UUID, command: DiagramCommand) -> DiagramView | None:
        await Queries(self.session, task_id=self.task_id).chat_row(chat_id)
        row: DiagramRow | None = await self.session.scalar(
            select(DiagramRow).where(
                DiagramRow.task_id == self.task_id,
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
        self,
        chat_id: UUID,
        command: DiagramCommand,
        message_id: UUID,
        source_identity: DiagramSourceIdentity,
        generated: GeneratedDiagram,
    ) -> DiagramView:
        if source_identity.task_id != self.task_id:
            raise Missing("diagram")
        result: DiagramView = _svg_diagram_view(message_id, source_identity, generated)
        await Queries(self.session, task_id=self.task_id).chat_row(chat_id, lock=True)
        replay: DiagramView | None = await self.replay(chat_id, command)
        if replay is not None:
            return replay
        await Queries(self.session, task_id=self.task_id).chat_row(chat_id, require_open=True)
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
                task_id=self.task_id,
                chat_id=chat_id,
                operation_id=command.operation_id,
                command_json=command.model_dump_json(),
                result_json=result.model_dump_json(),
                svg=generated.preview.data.decode("utf-8"),
            )
        )
        await self.session.flush()
        return result

    async def get(self, message_id: UUID) -> tuple[DiagramView, DiagramArtifact]:
        row: DiagramRow | None = await self.session.scalar(
            select(DiagramRow).where(
                DiagramRow.task_id == self.task_id,
                DiagramRow.message_id == message_id,
            )
        )
        if row is None:
            raise Missing("diagram")
        await Queries(self.session, task_id=self.task_id).chat_row(row.chat_id)
        return DiagramView.model_validate_json(row.result_json), DiagramArtifact(
            "svg", "image/svg+xml", row.svg.encode("utf-8")
        )

    async def list_messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        await Queries(self.session, task_id=self.task_id).chat_row(chat_id)
        return tuple(
            await self.session.scalars(
                select(DiagramRow.message_id).where(
                    DiagramRow.task_id == self.task_id,
                    DiagramRow.chat_id == chat_id,
                )
            )
        )


def _svg_diagram_view(
    message_id: UUID, source_identity: DiagramSourceIdentity, generated: GeneratedDiagram
) -> DiagramView:
    # This MVP table stores UTF-8 PlantUML/SVG, not arbitrary media attachments.
    if (generated.source_document.file_format, generated.source_document.mime_type) != (
        "puml",
        "text/plain; charset=utf-8",
    ) or (generated.preview.file_format, generated.preview.mime_type) != ("svg", "image/svg+xml"):
        raise ValueError("chat_diagrams requires UTF-8 PlantUML source and sanitized SVG preview")
    return DiagramView(
        message_id=message_id,
        task_id=source_identity.task_id,
        source=source_identity.source,
        revision_label=source_identity.revision_label,
        model_digest=source_identity.model_digest,
        projection=PlantUMLProjection(
            view_id=generated.manifest.view_id,
            view_name=generated.manifest.view_name,
            profile=generated.manifest.profile,
            nodes=generated.manifest.nodes,
            edges=generated.manifest.edges,
            puml=generated.source_document.data.decode("utf-8"),
        ),
        svg_digest=generated.preview.digest,
    )
