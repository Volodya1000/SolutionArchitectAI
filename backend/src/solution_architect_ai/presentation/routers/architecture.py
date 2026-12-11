from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    ViewProjection,
)
from solution_architect_ai.presentation.api_models import DraftFailure
from solution_architect_ai.presentation.dependencies.architecture import (
    ReadArchitecture,
    ReadDraftProjection,
    ReadDraftRevision,
    WriteCatalogImport,
    WriteDraftEdit,
    WriteDraftImport,
)

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}/architecture-draft",
    tags=["Architecture drafts"],
    route_class=DishkaRoute,
    responses={409: {"model": DraftFailure}},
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


@router.post("/import-catalog")
async def import_catalog(request: WriteCatalogImport) -> DraftView:
    return await request.service.import_catalog(request.body)
