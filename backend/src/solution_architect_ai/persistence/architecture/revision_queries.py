from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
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
        row.base_head,
    )


async def read_draft_revisions(session: AsyncSession, task_id: UUID) -> tuple[DraftRevision, ...]:
    rows: tuple[ArchitectureRevisionRow, ...] = tuple(
        await session.scalars(
            select(ArchitectureRevisionRow)
            .where(ArchitectureRevisionRow.task_id == task_id)
            .order_by(ArchitectureRevisionRow.version.desc())
        )
    )
    return tuple(revision_value(row) for row in rows)
