import asyncio
from typing import Literal
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Request, Response

from solution_architect_ai.application.models.inbound.sketch_models import SketchCommand, SketchView
from solution_architect_ai.presentation.dependencies.sketches import ReadSketch, WriteSketch

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["AI sketches"], route_class=DishkaRoute
)


@router.get("/chats/{chat_id}/sketches")
async def history(chat_id: UUID, response: Response, service: ReadSketch) -> tuple[SketchView, ...]:
    response.headers["Cache-Control"] = "private, no-store"
    return await service.history(chat_id)


async def _cancel_on_disconnect(request: Request, generation: asyncio.Task[SketchView]) -> None:
    while not generation.done():
        if await request.is_disconnected():
            generation.cancel()
            return
        await asyncio.sleep(0.1)


@router.post("/chats/{chat_id}/sketches", status_code=201)
async def create(
    chat_id: UUID, body: SketchCommand, request: Request, response: Response, service: WriteSketch
) -> SketchView:
    response.headers["Cache-Control"] = "private, no-store"
    # A disconnected client cannot leave unbounded generation running. A response
    # lost after commit is recovered by replaying the same operation identifier.
    generation: asyncio.Task[SketchView] = asyncio.create_task(service.create(chat_id, body))
    watcher: asyncio.Task[None] = asyncio.create_task(_cancel_on_disconnect(request, generation))
    try:
        return await generation
    finally:
        watcher.cancel()
        # Join the request-owned watcher on success, failure and cancellation.
        await asyncio.gather(watcher, return_exceptions=True)


@router.get("/sketches/{sketch_id}")
async def get(sketch_id: UUID, response: Response, service: ReadSketch) -> SketchView:
    response.headers["Cache-Control"] = "private, no-store"
    result: SketchView
    result, _ = await service.get(sketch_id)
    return result


@router.get("/sketches/{sketch_id}/files/{file_format}", response_class=Response)
async def download(
    sketch_id: UUID, file_format: Literal["svg", "puml"], service: ReadSketch
) -> Response:
    result: SketchView
    svg: bytes
    result, svg = await service.get(sketch_id)
    return Response(
        content=svg if file_format == "svg" else result.puml,
        media_type="image/svg+xml" if file_format == "svg" else "text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'inline; filename="sketch-{sketch_id}.{file_format}"',
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
