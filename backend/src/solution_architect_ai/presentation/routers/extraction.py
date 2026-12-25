from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Depends, Query

from solution_architect_ai.application.models.inbound.extraction_models import (
    AnswerHistorySelection,
    ExtractionHistory,
    ExtractionMatches,
    ExtractionStart,
    ExtractionSummary,
    ExtractionView,
)
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryAvailability,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.inbound.requirement_briefs import (
    BriefBasis,
    BriefMismatch,
    ChooseBrief,
    ProposedBrief,
    RequirementBrief,
)
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.presentation.dependencies.conversations import (
    extraction_retry_service,
    extraction_service,
    requirement_briefs,
    task_scope,
)

routes: APIRouter = APIRouter(route_class=DishkaRoute)


@routes.get("/extractions/{run_id}/briefs")
async def brief_list(
    run_id: UUID, service: Annotated[RequirementBriefService, Depends(requirement_briefs)]
) -> list[RequirementBrief]:
    return await service.list_briefs(run_id)


@routes.put("/extractions/{run_id}/briefs/{item_id}")
async def choose_brief(
    run_id: UUID,
    item_id: UUID,
    body: ChooseBrief,
    service: Annotated[RequirementBriefService, Depends(requirement_briefs)],
) -> RequirementBrief | BriefMismatch:
    return await service.choose(run_id, item_id, body)


@routes.post("/extractions/{run_id}/briefs/{item_id}/suggest")
async def suggest_brief(
    run_id: UUID,
    item_id: UUID,
    body: BriefBasis,
    service: Annotated[RequirementBriefService, Depends(requirement_briefs)],
) -> ProposedBrief | BriefMismatch:
    return await service.suggest(run_id, item_id, body)


@routes.get("/extractions/{run_id}/retry")
async def retry_availability(
    run_id: UUID, service: Annotated[ExtractionRetryService, Depends(extraction_retry_service)]
) -> ExtractionRetryAvailability:
    return await service.availability(run_id)


@routes.post("/extractions/{run_id}/retry", status_code=202)
async def retry_extraction(
    run_id: UUID,
    body: ExtractionRetry,
    service: Annotated[ExtractionRetryService, Depends(extraction_retry_service)],
) -> ExtractionRetryReceipt:
    return await service.retry(run_id, body)


@routes.post("/extractions", status_code=202)
async def start(
    body: ExtractionStart,
    service: Annotated[RequirementsExtractionService, Depends(extraction_service)],
) -> ExtractionView:
    return await service.start(body)


@routes.get("/extractions")
async def list_extractions(
    service: Annotated[RequirementsExtractionService, Depends(extraction_service)],
) -> list[ExtractionView]:
    return await service.list_runs()


@routes.get("/extractions/history")
async def history(
    service: Annotated[RequirementsExtractionService, Depends(extraction_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExtractionHistory:
    return await service.list_history(limit=limit, offset=offset)


@routes.get("/extractions/matching")
async def matching(
    service: Annotated[RequirementsExtractionService, Depends(extraction_service)],
    version_ids: Annotated[list[UUID], Query(min_length=1, max_length=20)],
    analysis_scope: Annotated[str, Query(max_length=1000)],
    answer_history_mode: Literal["reuse", "new"] = "reuse",
    answer_history_id: UUID | None = None,
) -> ExtractionMatches:
    return await service.get_matching(
        version_ids,
        analysis_scope,
        AnswerHistorySelection(mode=answer_history_mode, history_id=answer_history_id),
    )


@routes.get("/extractions/{run_id}/status")
async def get_status(
    run_id: UUID, service: Annotated[RequirementsExtractionService, Depends(extraction_service)]
) -> ExtractionSummary:
    return await service.get_status(run_id)


@routes.get("/extraction-operations/{operation_id}")
async def get_operation(
    operation_id: UUID,
    service: Annotated[RequirementsExtractionService, Depends(extraction_service)],
) -> ExtractionView:
    return await service.get_operation(operation_id)


@routes.get("/extractions/{run_id}")
async def get(
    run_id: UUID, service: Annotated[RequirementsExtractionService, Depends(extraction_service)]
) -> ExtractionView:
    return await service.get(run_id)


@routes.post("/extractions/{run_id}/cancel")
async def cancel(
    run_id: UUID, service: Annotated[RequirementsExtractionService, Depends(extraction_service)]
) -> ExtractionView:
    return await service.cancel(run_id)


router: APIRouter = APIRouter(prefix="/api", route_class=DishkaRoute)
router.include_router(routes)
scoped_router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", dependencies=[Depends(task_scope)], route_class=DishkaRoute
)
scoped_router.include_router(routes)
