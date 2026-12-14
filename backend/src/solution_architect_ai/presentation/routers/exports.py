from typing import Final

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Response

from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.export_models import (
    ExportFile,
    ExportPin,
    ExportPreview,
)
from solution_architect_ai.presentation.dependencies.exports import ReadExport
from solution_architect_ai.presentation.file_responses import file_response, file_response_spec

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}/draft-export", tags=["Draft export"], route_class=DishkaRoute
)
_TYPES: Final[dict[str, str]] = {
    "zip": "application/zip",
    "html": "text/html",
    "json": "application/json",
    "svg": "image/svg+xml",
    "puml": "text/plain",
}


@router.post("/preview")
async def preview_export(body: DraftDiagramSource, service: ReadExport) -> ExportPreview:
    return await service.preview(body)


@router.post(
    "/{file}",
    response_class=Response,
    responses={200: file_response_spec(tuple(_TYPES.values()), etag=True)},
)
async def download_export(file: ExportFile, body: ExportPin, service: ReadExport) -> Response:
    data: bytes = await service.download(body, file)
    return file_response(data, file.value, _TYPES[file.suffix], etag=True)
