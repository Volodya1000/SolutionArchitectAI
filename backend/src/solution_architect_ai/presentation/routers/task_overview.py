from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.overview_models import TaskOverview
from solution_architect_ai.application.services.task_overview_service import TaskOverviewService

router: APIRouter = APIRouter(prefix="/api/tasks", tags=["Tasks"], route_class=DishkaRoute)


@router.get("/{task_id}/overview")
async def get_overview(
    task_id: UUID,
    service: FromDishka[TaskOverviewService],
    run_id: UUID | None = None,
) -> TaskOverview:
    """Read one consistent task projection without starting any background work."""
    return await service.get(task_id, run_id)
