from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.check_models import (
    CheckCommand,
    CheckJournal,
    CheckRecord,
)
from solution_architect_ai.presentation.dependencies.checks import ReadChecks, WriteChecks

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}/architecture-checks",
    tags=["Architecture checks"],
    route_class=DishkaRoute,
)


@router.get("/runs")
async def check_journal(service: ReadChecks) -> CheckJournal:
    return await service.journal()


@router.post("/runs")
async def run_check(service: WriteChecks, command: CheckCommand) -> CheckRecord:
    return await service.run(command)
