from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.overview_models import StoredTaskOverview


class OverviewReader(Protocol):
    async def get(self, binding: TaskBinding, run_id: UUID | None) -> StoredTaskOverview: ...
