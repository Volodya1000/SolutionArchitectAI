from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Query

from solution_architect_ai.application.models.analysis_models import (
    AnalysisArtifactView,
    ImportAnalysis,
)
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.presentation.dependencies.architecture import (
    ReadArchitectureAnalysis,
    WriteArchitectureAnalysis,
)

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", route_class=DishkaRoute, tags=["Accepted architecture analysis"]
)


@router.post("/architecture-draft/import-analysis")
async def import_analysis(body: ImportAnalysis, service: WriteArchitectureAnalysis) -> DraftView:
    return await (await service).import_analysis(body)


@router.get("/architecture/analyses/{run_id}/artifacts/{artifact}")
async def analysis_artifact(
    run_id: UUID,
    artifact: Literal["A-01", "A-06", "A-07"],
    service: ReadArchitectureAnalysis,
    cycle: Annotated[int, Query(ge=0)] = 0,
) -> AnalysisArtifactView:
    return await (await service).artifact(run_id, cycle, artifact)
