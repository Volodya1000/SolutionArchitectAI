import logging
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import ScalarResult, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Conflict, Missing
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
)
from solution_architect_ai.application.models.outbound.extraction_models import (
    PartResult,
)
from solution_architect_ai.domain.runs import (
    RunStatus,
)
from solution_architect_ai.persistence.extractions.extraction_models import (
    ExtractionPartRow,
    ExtractionRow,
)
from solution_architect_ai.persistence.extractions.extraction_progress_queries import (
    read_part_progress,
)
from solution_architect_ai.persistence.extractions.extraction_run_queries import read_extraction_row
from solution_architect_ai.persistence.stored_data import (
    read_stored_json,
    read_stored_value,
)

logger: logging.Logger = logging.getLogger(__name__)


class ExtractionPartsStore:
    def __init__(self, session: AsyncSession, task_id: UUID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def save_part(self, run_id: UUID, part: PartResult) -> None:
        row: ExtractionRow = await read_extraction_row(
            self.session, self.task_id, run_id, lock=True
        )
        if (
            read_stored_value(
                TypeAdapter(RunStatus),
                row.status,
                strict=False,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
            != RunStatus.RUNNING
        ):
            raise Conflict("extraction_not_running")
        view: ExtractionView = read_stored_json(
            ExtractionView,
            row.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        if await self._read_part(run_id, part.part_id) is not None:
            return
        self.session.add(
            ExtractionPartRow(
                id=uuid4(), run_id=run_id, part_id=part.part_id, result_json=part.model_dump_json()
            )
        )
        await self.session.flush()
        view.progress.completed_parts, view.coverage.processed_fragments = await read_part_progress(
            self.session, run_id
        )
        row.snapshot_json = view.model_dump_json()

    async def get_part(self, run_id: UUID, part_id: str) -> PartResult | None:
        await read_extraction_row(self.session, self.task_id, run_id)
        return await self._read_part(run_id, part_id)

    async def _read_part(self, run_id: UUID, part_id: str) -> PartResult | None:
        payload: str | None = await self.session.scalar(
            select(ExtractionPartRow.result_json).where(
                ExtractionPartRow.run_id == run_id, ExtractionPartRow.part_id == part_id
            )
        )
        if payload is None:
            return None
        part: PartResult = read_stored_json(
            PartResult, payload, failure=StoredExtractionCorrupt("stored_result_corrupt")
        )
        if part.part_id != part_id:
            raise StoredExtractionCorrupt("stored_result_corrupt")
        return part

    async def parts(self, run_id: UUID) -> list[PartResult]:
        return await self.read_parts(run_id, strict=True)

    async def read_parts(self, run_id: UUID, *, strict: bool) -> list[PartResult]:
        await read_extraction_row(self.session, self.task_id, run_id)
        rows: ScalarResult[ExtractionPartRow] = await self.session.scalars(
            select(ExtractionPartRow)
            .where(ExtractionPartRow.run_id == run_id)
            .order_by(ExtractionPartRow.id)
        )
        parts: list[PartResult] = []
        row: ExtractionPartRow
        for row in rows:
            try:
                parts.append(PartResult.model_validate_json(row.result_json))
            except ValidationError:
                if strict:
                    raise StoredExtractionCorrupt("stored_result_corrupt") from None
                logger.error("extraction_part_corrupt run_id=%s part_id=%s", run_id, row.part_id)
        return parts

    async def reverify_part(self, run_id: UUID, part: PartResult) -> None:
        row: ExtractionRow = await read_extraction_row(
            self.session, self.task_id, run_id, lock=True
        )
        if (
            read_stored_value(
                TypeAdapter(RunStatus),
                row.status,
                strict=False,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
            == RunStatus.COMPLETED
        ):
            # A concurrent finalizer already committed the immutable result.
            return
        if (
            read_stored_value(
                TypeAdapter(RunStatus),
                row.status,
                strict=False,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
            != RunStatus.RUNNING
        ):
            raise Conflict("extraction_not_running")
        stored: ExtractionPartRow | None = await self.session.scalar(
            select(ExtractionPartRow).where(
                ExtractionPartRow.run_id == run_id, ExtractionPartRow.part_id == part.part_id
            )
        )
        if stored is None:
            raise Missing("extraction_part")
        previous: PartResult = read_stored_json(
            PartResult,
            stored.result_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        if [item.id for item in previous.requirements] != [item.id for item in part.requirements]:
            raise Conflict("requirement_identity_changed")
        stored.result_json = part.model_dump_json()
