from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends

from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskExportFactory
from solution_architect_ai.application.services.export_service import ExportService


@inject
async def read_export(task_id: UUID, factory: FromDishka[TaskExportFactory]) -> ExportService:
    return await factory.export_for_task(task_id)


ReadExport = Annotated[ExportService, Depends(read_export)]
