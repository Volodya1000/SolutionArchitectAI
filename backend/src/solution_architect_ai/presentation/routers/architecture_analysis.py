from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.analysis_models import AnalysisArtifactView
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.presentation.dependencies.architecture import (
    ReadAnalysisArtifact,
    WriteAnalysisImport,
)

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", route_class=DishkaRoute, tags=["Accepted architecture analysis"]
)


@router.post("/architecture-draft/import-analysis")
async def import_analysis(request: WriteAnalysisImport) -> DraftView:
    return await request.service.import_analysis(request.body)


@router.get("/architecture/analyses/{run_id}/artifacts/{artifact}")
async def analysis_artifact(request: ReadAnalysisArtifact) -> AnalysisArtifactView:
    return await request.service.artifact(request.run_id, request.cycle, request.artifact)
