from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.architecture_dto import (
    DraftFailure,
    DraftView,
    EditDraft,
    ImportDraft,
    ViewProjection,
)
from solution_architect_ai.presentation.dependencies.architecture import (
    ReadArchitecture,
    WriteArchitecture,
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
    return await (await service).get()


@router.put("")
async def import_draft(body: ImportDraft, service: WriteArchitecture) -> DraftView:
    """Import a runtime snapshot, retaining invalid input and structural diagnostics."""
    return await (await service).import_draft(body)


@router.post("/commands")
async def edit_draft(body: EditDraft, service: WriteArchitecture) -> DraftView:
    """Apply domain commands atomically and save a new draft revision, even if invalid."""
    return await (await service).edit(body)


@router.get("/last-valid")
async def get_last_valid(service: ReadArchitecture) -> DraftView:
    return await (await service).get(last_valid=True)


@router.get("/revisions/{version}")
async def get_revision(version: int, service: ReadArchitecture) -> DraftView:
    return await (await service).get(version)


@router.get("/views/{view_id}")
async def get_view(
    view_id: UUID,
    service: ReadArchitecture,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> ViewProjection:
    return await (await service).projection(view_id, version)
