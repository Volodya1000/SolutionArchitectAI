from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.services.diagram_service import DiagramService
from solution_architect_ai.application.services.export_service import ExportService


class TaskDiagramFactory(Protocol):
    async def for_task(self, task_id: UUID) -> DiagramService: ...


class TaskExportFactory(Protocol):
    async def export_for_task(self, task_id: UUID) -> ExportService: ...
