from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.architecture_dto import (
    DraftFailure,
    DraftView,
    ViewProjection,
)
from solution_architect_ai.presentation.dependencies.architecture import (
    ReadArchitecture,
    ReadDraftProjection,
    ReadDraftRevision,
    WriteDraftEdit,
    WriteDraftImport,
)

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}/architecture-draft",
    tags=["Architecture drafts"],
    route_class=DishkaRoute,
    responses={409: {"model": DraftFailure}},
)


async def architecture_error(_request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, ArchitectureFailure):
        raise TypeError("Expected ArchitectureFailure")
    return JSONResponse(
        status_code=error.status_code,
        content=DraftFailure(code=error.code, message=str(error)).model_dump(),
    )


@router.get("")
async def get_draft(service: ReadArchitecture) -> DraftView:
    return await service.get()


@router.put("")
async def import_draft(request: WriteDraftImport) -> DraftView:
    """Import a runtime snapshot, retaining invalid input and structural diagnostics."""
    return await request.service.import_draft(request.body)


@router.post("/commands")
async def edit_draft(request: WriteDraftEdit) -> DraftView:
    """Apply domain commands atomically and save a new draft revision, even if invalid."""
    return await request.service.edit(request.body)


@router.get("/last-valid")
async def get_last_valid(service: ReadArchitecture) -> DraftView:
    return await service.get(last_valid=True)


@router.get("/revisions/{version}")
async def get_revision(request: ReadDraftRevision) -> DraftView:
    return await request.service.get(request.version)


@router.get("/views/{view_id}")
async def get_view(request: ReadDraftProjection) -> ViewProjection:
    return await request.service.projection(request.view_id, request.version)
