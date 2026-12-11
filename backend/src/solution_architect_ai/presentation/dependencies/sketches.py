from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends

from solution_architect_ai.application.protocols.inbound.sketch_protocols import TaskSketchFactory
from solution_architect_ai.application.services.sketch_service import SketchService


@inject
async def read_sketch_service(
    task_id: UUID, factory: FromDishka[TaskSketchFactory]
) -> SketchService:
    return await factory.for_task(task_id)


@inject
async def write_sketch_service(
    task_id: UUID, factory: FromDishka[TaskSketchFactory]
) -> SketchService:
    return await factory.for_task(task_id, write=True)


ReadSketch = Annotated[SketchService, Depends(read_sketch_service)]
WriteSketch = Annotated[SketchService, Depends(write_sketch_service)]
