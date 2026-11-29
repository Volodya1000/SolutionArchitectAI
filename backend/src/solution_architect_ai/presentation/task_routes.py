from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter

from solution_architect_ai.application.models.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.services.task_service import TaskService

router: APIRouter = APIRouter(prefix="/api", tags=["Tasks"], route_class=DishkaRoute)


@router.post("/projects/{project_id}/tasks")
async def prepare_task(
    project_id: UUID, body: CreateTask, service: FromDishka[TaskService]
) -> TaskBinding:
    """Persist an initializing task intent; Git initialization follows in the publication block."""
    return await service.prepare(project_id, body)


@router.get("/tasks/{task_id}")
async def get_task(task_id: UUID, service: FromDishka[TaskService]) -> TaskBinding:
    return await service.authorize(task_id)
