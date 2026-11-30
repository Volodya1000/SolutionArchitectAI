from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.services.diagram_service import DiagramService


class TaskDiagramFactory(Protocol):
    async def for_task(self, task_id: UUID) -> DiagramService: ...
