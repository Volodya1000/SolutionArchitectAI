from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.persistence.extractions.extraction_models import (
    ExtractionRow,
)


async def read_extraction_row(
    session: AsyncSession, task_id: UUID, run_id: UUID, *, lock: bool = False
) -> ExtractionRow:
    query: Select[ExtractionRow] = select(ExtractionRow).where(
        ExtractionRow.id == run_id, ExtractionRow.task_id == task_id
    )
    row: ExtractionRow | None = await session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise Missing("extraction")
    return row
