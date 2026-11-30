from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.services.task_service import TaskService

router: APIRouter = APIRouter(prefix="/api", tags=["Tasks"], route_class=DishkaRoute)


@router.post("/projects/{project_id}/tasks", status_code=201)
async def prepare_task(
    project_id: UUID,
    body: CreateTask,
    service: FromDishka[TaskService],
    publications: FromDishka[TaskArchitecturePublicationFactory],
) -> TaskBinding:
    """Create a server-bound task and atomically initialize its branch from main."""
    return await service.create(project_id, body, publications)


@router.get("/tasks/{task_id}")
async def get_task(task_id: UUID, service: FromDishka[TaskService]) -> TaskBinding:
    return await service.authorize(task_id)
