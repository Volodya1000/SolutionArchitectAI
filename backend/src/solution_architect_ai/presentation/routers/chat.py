import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from time import monotonic
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse

from solution_architect_ai.application.models.inbound.chat_dto import (
    ChangeDiscussionState,
    ChatCreate,
    ChatSnapshot,
    ChatTitleEvent,
    ChatUpdate,
    ChatView,
    DiscussionStateView,
    ModelStatus,
    Preferences,
    RunSnapshotEvent,
    RunView,
    StartRun,
)
from solution_architect_ai.application.models.inbound.model_connection import (
    CheckModel,
    ModelCheckResult,
    ModelConnection,
)
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.application.services.model_connection_service import (
    ModelConnectionService,
)
from solution_architect_ai.presentation.api_models import APIError, ApiFailure, HealthStatus
from solution_architect_ai.presentation.dependencies.conversations import chat_service, task_scope

routes: APIRouter = APIRouter(route_class=DishkaRoute)
global_router: APIRouter = APIRouter(route_class=DishkaRoute)


class EventStreamResponse(StreamingResponse):
    media_type: str = "text/event-stream"


@global_router.get("/model")
async def model_status(service: Annotated[ChatService, Depends(chat_service)]) -> ModelStatus:
    return await service.model_status()


@global_router.get("/model/connection")
async def model_connection(service: FromDishka[ModelConnectionService]) -> ModelConnection:
    return service.connection


@global_router.post("/model/check")
async def check_model(
    body: CheckModel, service: FromDishka[ModelConnectionService]
) -> ModelCheckResult:
    return await service.check(body)


@routes.get("/chats", responses={503: {"model": APIError}})
async def chats(service: Annotated[ChatService, Depends(chat_service)]) -> list[ChatView]:
    return await service.list_chats()


@routes.post("/chats", status_code=201, responses={503: {"model": APIError}})
async def create_chat(
    body: ChatCreate, service: Annotated[ChatService, Depends(chat_service)]
) -> ChatView:
    return await service.create_chat(body)


@routes.patch("/chats/{chat_id}", responses={404: {"model": APIError}, 503: {"model": APIError}})
async def update_chat(
    chat_id: UUID, body: ChatUpdate, service: Annotated[ChatService, Depends(chat_service)]
) -> ChatView:
    return await service.update_chat(chat_id, body)


@routes.get("/chats/{chat_id}", responses={404: {"model": APIError}, 503: {"model": APIError}})
async def snapshot(
    chat_id: UUID, service: Annotated[ChatService, Depends(chat_service)]
) -> ChatSnapshot:
    return await service.snapshot(chat_id)


@routes.post(
    "/chats/{chat_id}/state",
    responses={404: {"model": APIError}, 409: {"model": ApiFailure}, 503: {"model": APIError}},
)
async def change_state(
    chat_id: UUID,
    body: ChangeDiscussionState,
    service: Annotated[ChatService, Depends(chat_service)],
) -> DiscussionStateView:
    return await service.change_discussion_state(chat_id, body)


@routes.post(
    "/chats/{chat_id}/runs",
    status_code=202,
    responses={404: {"model": APIError}, 409: {"model": ApiFailure}, 503: {"model": APIError}},
)
async def start(
    chat_id: UUID, body: StartRun, service: Annotated[ChatService, Depends(chat_service)]
) -> RunView:
    return await service.start(chat_id, body)


@routes.get("/runs/{run_id}", responses={404: {"model": APIError}, 503: {"model": APIError}})
async def run(run_id: UUID, service: Annotated[ChatService, Depends(chat_service)]) -> RunView:
    return await service.run(run_id)


@routes.post(
    "/runs/{run_id}/cancel", responses={404: {"model": APIError}, 503: {"model": APIError}}
)
async def cancel(run_id: UUID, service: Annotated[ChatService, Depends(chat_service)]) -> RunView:
    return await service.cancel(run_id)


def _format_sse_data(event_id: int | str, data: str) -> str:
    return f"id: {event_id}\ndata: {data}\n\n"


def _format_sse_comment(comment: str) -> str:
    return f": {comment}\n\n"


async def events(
    run_id: UUID,
    lookup: Callable[[UUID], Awaitable[RunView]],
    request: Request,
    *,
    chat_lookup: Callable[[UUID], Awaitable[ChatView]] | None = None,
) -> AsyncGenerator[str]:
    sequence: int = -1
    while not await request.is_disconnected():
        current: RunView = await lookup(run_id)
        if current.sequence > sequence:
            sequence = current.sequence
            event: RunSnapshotEvent = RunSnapshotEvent(
                run_id=run_id, sequence=sequence, payload=current
            )
            yield _format_sse_data(sequence, event.model_dump_json())
        if current.status.terminal:
            async for title_event in completed_title_events(current, chat_lookup, request):
                yield title_event
            return
        yield _format_sse_comment("heartbeat")
        await asyncio.sleep(0.15)


async def completed_title_events(
    current: RunView, lookup: Callable[[UUID], Awaitable[ChatView]] | None, request: Request
) -> AsyncGenerator[str]:
    if current.status != "completed" or lookup is None:
        return
    async for event in title_events(current, lookup, request):
        yield event


async def title_events(
    run_snapshot: RunView, lookup: Callable[[UUID], Awaitable[ChatView]], request: Request
) -> AsyncGenerator[str]:
    deadline: float = monotonic() + 40
    revision: int = -1
    while not await request.is_disconnected():
        chat: ChatView = await lookup(run_snapshot.chat_id)
        final: bool = chat.title_state not in {"pending", "running"} or monotonic() >= deadline
        if chat.title_revision > revision or final:
            revision = chat.title_revision
            event: ChatTitleEvent = ChatTitleEvent(
                run_id=run_snapshot.id, payload=chat, final=final
            )
            yield _format_sse_data(f"title:{revision}", event.model_dump_json())
        if final:
            return
        yield _format_sse_comment("title pending")
        await asyncio.sleep(0.15)


@routes.get(
    "/runs/{run_id}/events",
    response_class=EventStreamResponse,
    response_model=RunSnapshotEvent | ChatTitleEvent,
    responses={
        200: {"headers": {"X-Accel-Buffering": {"schema": {"type": "string", "const": "no"}}}},
        404: {"model": APIError},
        503: {"model": APIError},
    },
)
async def stream(
    run_id: UUID, request: Request, service: Annotated[ChatService, Depends(chat_service)]
) -> StreamingResponse:
    await service.run(run_id)
    return StreamingResponse(
        events(run_id, service.run, request, chat_lookup=service.chat),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )


@global_router.get("/preferences", responses={404: {"model": APIError}, 503: {"model": APIError}})
async def preferences(service: Annotated[ChatService, Depends(chat_service)]) -> Preferences:
    return await service.preferences()


@global_router.put("/preferences", responses={404: {"model": APIError}, 503: {"model": APIError}})
async def save_preferences(
    body: Preferences, service: Annotated[ChatService, Depends(chat_service)]
) -> Preferences:
    return await service.save_preferences(body)


@global_router.get(
    "/health/ready", response_model=HealthStatus, responses={503: {"model": APIError}}
)
async def ready(
    service: Annotated[ChatService, Depends(chat_service)], request: Request
) -> HealthStatus | JSONResponse:
    tasks: list[asyncio.Task[None]] = getattr(request.app.state, "worker_tasks", [])
    if any(task.done() for task in tasks):
        return JSONResponse(status_code=503, content={"code": "required_worker_unavailable"})
    await service.ready()
    return HealthStatus(status="ready")


@global_router.get("/health/live")
async def live() -> HealthStatus:
    return HealthStatus(status="alive")


router: APIRouter = APIRouter(prefix="/api", route_class=DishkaRoute)
router.include_router(global_router)
router.include_router(routes)
scoped_router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", dependencies=[Depends(task_scope)], route_class=DishkaRoute
)
scoped_router.include_router(routes)
