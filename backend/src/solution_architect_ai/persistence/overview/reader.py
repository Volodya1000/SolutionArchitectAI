from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.overview_models import StoredTaskOverview
from solution_architect_ai.persistence.overview.queries import OVERVIEW_QUERY
from solution_architect_ai.persistence.stored_data import read_stored_model


class SqlAlchemyOverviewReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session: AsyncSession = session

    async def get(self, binding: TaskBinding, run_id: UUID | None) -> StoredTaskOverview:
        value: object = await self._session.scalar(
            text(OVERVIEW_QUERY),
            {
                "task_id": binding.task_id,
                "workspace_id": binding.workspace_id,
                "repository_id": binding.repository_id,
                "run_id": run_id,
            },
        )
        if value is None:
            raise Missing("task")
        snapshot: StoredTaskOverview = read_stored_model(
            StoredTaskOverview,
            value,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        if run_id is not None and snapshot.selected_analysis is None:
            raise Missing("extraction")
        if (
            snapshot.selected_analysis is not None
            and snapshot.selected_analysis.invalid_questions_count
        ):
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        return snapshot
