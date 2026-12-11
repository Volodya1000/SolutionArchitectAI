from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.services.sketch_service import SketchService


class TaskSketchFactory(Protocol):
    async def for_task(self, task_id: UUID, *, write: bool = False) -> SketchService: ...
