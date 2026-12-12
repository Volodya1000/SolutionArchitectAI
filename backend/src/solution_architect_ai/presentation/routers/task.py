from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    ProjectSummary,
    TaskBinding,
    TaskSummary,
)
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)

router: APIRouter = APIRouter(prefix="/api", tags=["Tasks"], route_class=DishkaRoute)


@router.post("/projects/{project_id}/tasks", status_code=201)
async def prepare_task(
    project_id: UUID,
    body: CreateTask,
    service: FromDishka[WorkspacePublicationService],
) -> TaskBinding:
    """Create a server-bound task and atomically initialize its branch from main."""
    return await service.create_task(project_id, body)


@router.get("/tasks/{task_id}")
async def get_task(task_id: UUID, service: FromDishka[TaskService]) -> TaskBinding:
    return await service.authorize(task_id)


@router.get("/projects")
async def projects(service: FromDishka[WorkspacePublicationService]) -> list[ProjectSummary]:
    return await service.list_projects()


@router.get("/projects/{project_id}/tasks")
async def tasks(project_id: UUID, service: FromDishka[TaskService]) -> list[TaskSummary]:
    return await service.list_tasks(project_id)
