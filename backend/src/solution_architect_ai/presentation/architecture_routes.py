from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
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
from solution_architect_ai.application.protocols.architecture_protocols import (
    TaskArchitectureFactory,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService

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
async def get_draft(task_id: UUID, factory: FromDishka[TaskArchitectureFactory]) -> DraftView:
    service: ArchitectureService = await factory.for_task(task_id)
    return await service.get(task_id)


@router.put("")
async def import_draft(
    task_id: UUID, body: ImportDraft, factory: FromDishka[TaskArchitectureFactory]
) -> DraftView:
    """Import a runtime snapshot, retaining invalid input and structural diagnostics."""
    service: ArchitectureService = await factory.for_task(task_id, write=True)
    return await service.import_draft(task_id, body)


@router.post("/commands")
async def edit_draft(
    task_id: UUID, body: EditDraft, factory: FromDishka[TaskArchitectureFactory]
) -> DraftView:
    """Apply domain commands atomically and save a new draft revision, even if invalid."""
    service: ArchitectureService = await factory.for_task(task_id, write=True)
    return await service.edit(task_id, body)


@router.get("/last-valid")
async def get_last_valid(task_id: UUID, factory: FromDishka[TaskArchitectureFactory]) -> DraftView:
    service: ArchitectureService = await factory.for_task(task_id)
    return await service.get(task_id, last_valid=True)


@router.get("/revisions/{version}")
async def get_revision(
    task_id: UUID, version: int, factory: FromDishka[TaskArchitectureFactory]
) -> DraftView:
    service: ArchitectureService = await factory.for_task(task_id)
    return await service.get(task_id, version)


@router.get("/views/{view_id}")
async def get_view(
    task_id: UUID,
    view_id: UUID,
    factory: FromDishka[TaskArchitectureFactory],
    version: Annotated[int | None, Query(ge=1)] = None,
) -> ViewProjection:
    service: ArchitectureService = await factory.for_task(task_id)
    return await service.projection(task_id, view_id, version)
