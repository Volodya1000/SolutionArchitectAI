from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Query

from solution_architect_ai.application.models.analysis_models import (
    AnalysisArtifactView,
    ImportAnalysis,
)
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.application.protocols.architecture_protocols import (
    TaskArchitectureAnalysisFactory,
)
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", route_class=DishkaRoute, tags=["Accepted architecture analysis"]
)


@router.post("/architecture-draft/import-analysis")
async def import_analysis(
    task_id: UUID, body: ImportAnalysis, services: FromDishka[TaskArchitectureAnalysisFactory]
) -> DraftView:
    service: ArchitectureAnalysisService = await services.analysis_for_task(task_id, write=True)
    return await service.import_analysis(task_id, body)


@router.get("/architecture/analyses/{run_id}/artifacts/{artifact}")
async def analysis_artifact(
    task_id: UUID,
    run_id: UUID,
    artifact: Literal["A-01", "A-06", "A-07"],
    services: FromDishka[TaskArchitectureAnalysisFactory],
    cycle: Annotated[int, Query(ge=0)] = 0,
) -> AnalysisArtifactView:
    service: ArchitectureAnalysisService = await services.analysis_for_task(task_id)
    return await service.artifact(task_id, run_id, cycle, artifact)
