from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.task_overview import task_overview
from solution_architect_ai.application.models.inbound.overview_models import TaskOverview
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.overview_models import StoredTaskOverview
from solution_architect_ai.application.protocols.outbound.overview_protocols import OverviewReader
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.task_service import TaskService


class TaskOverviewService:
    def __init__(
        self, reader: StoreContext[OverviewReader], task_service: TaskService, actor: ActorContext
    ) -> None:
        self._reader: StoreContext[OverviewReader] = reader
        self._tasks: TaskService = task_service
        self._actor: ActorContext = actor

    async def get(self, task_id: UUID, run_id: UUID | None = None) -> TaskOverview:
        binding: TaskBinding = await self._tasks.authorize(task_id)
        # Step 01 retains the standard-task command scope. Broader overview
        # navigation must wait for task-scoped documents and clarification APIs.
        if task_id != self._actor.task_id:
            raise Missing("task")
        reader: OverviewReader
        async with self._reader.open() as reader:
            snapshot: StoredTaskOverview = await reader.get(binding, run_id)
        return task_overview(snapshot, can_write=self._actor.can_write)
