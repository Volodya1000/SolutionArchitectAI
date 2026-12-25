from uuid import UUID

from sqlalchemy import ScalarResult, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.application.models.outbound.requirement_briefs import BriefSelection
from solution_architect_ai.persistence.extractions.extraction_models import (
    ExtractionRow,
    RequirementBriefRow,
)
from solution_architect_ai.persistence.extractions.extraction_run_queries import read_extraction_row
from solution_architect_ai.persistence.extractions.extraction_snapshot import (
    read_extraction_snapshot,
)


class SqlAlchemyRequirementBriefStore:
    def __init__(self, session: AsyncSession, *, task_id: UUID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def requirements(self, run_id: UUID, *, lock: bool) -> list[RequirementView]:
        row: ExtractionRow = await read_extraction_row(
            self.session, self.task_id, run_id, lock=lock
        )
        # A failed run can expose partial evidence without persisted candidates.
        snapshot: ExtractionView = read_extraction_snapshot(row)
        return snapshot.requirements if snapshot.candidates_saved else []

    async def choices(self, run_id: UUID) -> dict[UUID, BriefSelection]:
        rows: ScalarResult[RequirementBriefRow] = await self.session.scalars(
            select(RequirementBriefRow)
            .join(ExtractionRow, ExtractionRow.id == RequirementBriefRow.run_id)
            .where(ExtractionRow.task_id == self.task_id, ExtractionRow.id == run_id)
        )
        return {
            row.requirement_id: BriefSelection(
                row.requirement_id, row.fingerprint, row.revision, row.text
            )
            for row in rows
        }

    async def save(self, run_id: UUID, selection: BriefSelection) -> None:
        # The caller holds the task-scoped extraction lock through commit.
        await self.session.merge(
            RequirementBriefRow(
                run_id=run_id,
                requirement_id=selection.requirement_id,
                revision=selection.revision,
                fingerprint=selection.fingerprint,
                text=selection.text,
            )
        )
