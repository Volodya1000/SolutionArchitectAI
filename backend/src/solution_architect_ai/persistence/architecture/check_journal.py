from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.check_models import CheckCommand, CheckRecord
from solution_architect_ai.persistence.architecture.models import CheckRow
from solution_architect_ai.persistence.documents.document_models import DocumentVersionRow


def read_check(row: CheckRow) -> CheckRecord:
    record: CheckRecord = CheckRecord.model_validate_json(row.report_json)
    command: CheckCommand = record.command
    if (
        sha256(row.report_json.encode()).hexdigest() != row.report_digest
        or command.task_id != row.task_id
        or command.operation_id != row.operation_id
        or command.draft.version != row.draft_version
    ):
        raise ArchitectureFailure("invalid_check", "Check report identity mismatch")
    return record


class SqlAlchemyCheckJournal:
    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def latest_versions(self, document_ids: frozenset[UUID]) -> frozenset[UUID]:
        """Count all uploaded versions. Archiving a newer file must not revive an old sample."""
        if not document_ids:
            return frozenset()
        return frozenset(
            await self.session.scalars(
                select(DocumentVersionRow.version_id)
                .ext(distinct_on(DocumentVersionRow.file_id))
                .where(
                    DocumentVersionRow.task_id == self.actor.task_id,
                    DocumentVersionRow.file_id.in_(document_ids),
                )
                .order_by(
                    DocumentVersionRow.file_id,
                    DocumentVersionRow.uploaded_at.desc(),
                    DocumentVersionRow.version_id,
                )
            )
        )

    async def find_check(self, operation_id: UUID) -> CheckRecord | None:
        row: CheckRow | None = await self.session.get(CheckRow, (self.actor.task_id, operation_id))
        return read_check(row) if row else None

    async def check_history(self) -> tuple[CheckRecord, ...]:
        rows: tuple[CheckRow, ...] = tuple(
            await self.session.scalars(
                select(CheckRow)
                .where(CheckRow.task_id == self.actor.task_id)
                .order_by(CheckRow.created_at.desc(), CheckRow.operation_id)
            )
        )
        return tuple(read_check(row) for row in rows)

    async def save_check(self, record: CheckRecord) -> None:
        command: CheckCommand = record.command
        if (
            self.actor.task_id != command.task_id
            or self.actor.id != record.actor_id
            or not self.actor.can_write
        ):
            raise PermissionDenied("architecture_write_denied")
        report: str = record.model_dump_json()
        self.session.add(
            CheckRow(
                task_id=command.task_id,
                operation_id=command.operation_id,
                draft_version=command.draft.version,
                created_at=record.created_at,
                report_json=report,
                report_digest=sha256(report.encode()).hexdigest(),
            )
        )
        await self.session.flush()
