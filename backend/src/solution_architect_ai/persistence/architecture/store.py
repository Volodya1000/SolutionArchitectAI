from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StoredDataCorrupt
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.protocols.architecture_protocols import DraftRevision
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.persistence.architecture.models import (
    ArchitectureDraftRow,
    ArchitectureRevisionRow,
)
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.stored_data import read_stored_json_value


def revision_value(row: ArchitectureRevisionRow) -> DraftRevision:
    return DraftRevision(
        row.task_id,
        row.version,
        row.last_valid_version,
        row.raw_bytes.decode("utf-8"),
        row.canonical_json,
        read_stored_json_value(
            TypeAdapter(ValidationResult),
            row.validation_json,
            failure=StoredDataCorrupt("stored_architecture_validation_corrupt"),
        ),
        row.author_id,
        row.author_name,
        row.created_at,
    )


class SqlAlchemyArchitectureStore:
    def __init__(self, session: AsyncSession, *, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def authorize(self, task_id: UUID, *, write: bool = False) -> None:
        if task_id != self.actor.task_id or await self.session.get(TaskRow, task_id) is None:
            raise Missing("task")
        if write and not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")

    async def current(self, task_id: UUID, *, lock: bool = False) -> DraftRevision | None:
        await self.authorize(task_id, write=lock)
        # A task-row lock also serializes the first save when no draft row exists yet.
        if lock:
            await self.session.scalar(
                select(TaskRow).where(TaskRow.id == task_id).with_for_update()
            )
        row: ArchitectureDraftRow | None = await self.session.get(
            ArchitectureDraftRow, task_id, populate_existing=lock
        )
        return await self.revision(task_id, row.version) if row is not None else None

    async def revision(self, task_id: UUID, version: int) -> DraftRevision:
        await self.authorize(task_id)
        row: ArchitectureRevisionRow | None = await self.session.get(
            ArchitectureRevisionRow, (task_id, version)
        )
        if row is None:
            raise Missing("architecture_revision")
        return revision_value(row)

    async def append(
        self,
        task_id: UUID,
        expected_version: int,
        raw_json: str,
        canonical_json: str | None,
        *,
        validation: ValidationResult,
    ) -> DraftRevision:
        current: DraftRevision | None = await self.current(task_id, lock=True)
        version: int = current.version if current is not None else 0
        if version != expected_version:
            raise ArchitectureFailure(
                "draft_version_conflict", "Reopen the current draft before saving"
            )
        await self.session.execute(
            insert(ArchitectureDraftRow)
            .values(task_id=task_id, version=version)
            .on_conflict_do_nothing(index_elements=[ArchitectureDraftRow.task_id])
        )
        query: Select[ArchitectureDraftRow] = (
            select(ArchitectureDraftRow)
            .where(ArchitectureDraftRow.task_id == task_id)
            .execution_options(populate_existing=True)
        )
        draft: ArchitectureDraftRow = (await self.session.scalars(query)).one()
        draft.version = version + 1
        last_valid: int | None = (
            draft.version
            if validation.valid
            else (current.last_valid_version if current is not None else None)
        )
        row: ArchitectureRevisionRow = ArchitectureRevisionRow(
            task_id=task_id,
            version=draft.version,
            last_valid_version=last_valid,
            raw_bytes=raw_json.encode("utf-8"),
            canonical_json=canonical_json,
            validation_json=TypeAdapter(ValidationResult).dump_json(validation).decode(),
            author_id=self.actor.id,
            author_name=self.actor.name,
        )
        self.session.add(row)
        await self.session.flush()
        return revision_value(row)
