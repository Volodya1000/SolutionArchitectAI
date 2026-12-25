import asyncio
from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Depends, Query, Request, Response

from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchKind
from solution_architect_ai.application.models.inbound.sketch_models import (
    DocumentSketch,
    SketchCommand,
    SketchView,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.presentation.dependencies.conversations import document_service
from solution_architect_ai.presentation.dependencies.sketches import ReadSketch, WriteSketch
from solution_architect_ai.presentation.file_responses import DIAGRAM_FILE_SPEC, diagram_response

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["AI sketches"], route_class=DishkaRoute
)


@router.get("/chats/{chat_id}/sketches")
async def history(chat_id: UUID, service: ReadSketch) -> tuple[SketchView, ...]:
    return await service.history(chat_id)


async def _cancel_on_disconnect[T](request: Request, generation: asyncio.Task[T]) -> None:
    while not generation.done():
        if await request.is_disconnected():
            generation.cancel()
            return
        await asyncio.sleep(0.1)


@router.post("/chats/{chat_id}/sketches", status_code=201)
async def create(
    chat_id: UUID, body: SketchCommand, request: Request, service: WriteSketch
) -> SketchView:
    # A disconnected client cannot leave unbounded generation running. A response
    # lost after commit is recovered by replaying the same operation identifier.
    generation: asyncio.Task[SketchView] = asyncio.create_task(service.create(chat_id, body))
    return await _wait_for_result(request, generation)


@router.post("/document-versions/{version_id}/sketch")
async def prepare_document_sketch(
    version_id: UUID,
    kind: SketchKind,
    request: Request,
    service: WriteSketch,
    documents: Annotated[DocumentService, Depends(document_service)],
) -> DocumentSketch:
    return await _wait_for_result(
        request, asyncio.create_task(service.preview_document(version_id, kind, documents))
    )


async def _wait_for_result[T](request: Request, generation: asyncio.Task[T]) -> T:
    watcher: asyncio.Task[None] = asyncio.create_task(_cancel_on_disconnect(request, generation))
    try:
        return await generation
    finally:
        watcher.cancel()
        # Join the request-owned watcher on success, failure and cancellation.
        await asyncio.gather(watcher, return_exceptions=True)


@router.get("/sketches/{sketch_id}")
async def get(sketch_id: UUID, service: ReadSketch) -> SketchView:
    result: SketchView
    result, _ = await service.get(sketch_id)
    return result


@router.get(
    "/sketches/{sketch_id}/files/{file_format}",
    response_class=Response,
    responses={200: DIAGRAM_FILE_SPEC},
)
async def download(
    sketch_id: UUID,
    file_format: Literal["svg", "puml"],
    service: ReadSketch,
    as_attachment: Annotated[bool, Query(alias="download")] = False,
) -> Response:
    result: SketchView
    svg: bytes
    result, svg = await service.get(sketch_id)
    return diagram_response(
        svg, result.puml, f"sketch-{sketch_id}", file_format, download=as_attachment
    )
