from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka, inject
from fastapi import APIRouter, Depends, Response

from solution_architect_ai.application.models.inbound.data_models import ModelData
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramCommand,
    DiagramSelection,
    DiagramSource,
    DiagramView,
    DiagramViews,
    ModelView,
)
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskDiagramFactory
from solution_architect_ai.application.services.diagram_service import DiagramService


@inject
async def read_diagram_service(
    task_id: UUID, factory: FromDishka[TaskDiagramFactory]
) -> DiagramService:
    return await factory.for_task(task_id)


ReadDiagram = Annotated[DiagramService, Depends(read_diagram_service)]
router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["Model diagrams"], route_class=DishkaRoute
)


@router.get("/diagram-sources")
async def sources(service: ReadDiagram) -> tuple[DiagramChoice, ...]:
    return await service.choices()


@router.post("/diagram-views")
async def views(body: DiagramSource, service: ReadDiagram) -> DiagramViews:
    return await service.views(body)


@router.post("/model-data")
async def data(body: DiagramSource, service: ReadDiagram) -> ModelData:
    """Read the data catalogue and flow matrix from the selected authorized snapshot."""
    return await service.data(body)


@router.post("/model-data/export", response_class=Response)
async def export_data(body: DiagramSource, service: ReadDiagram) -> Response:
    """Download an escaped deterministic A-02 report for exactly the selected snapshot."""
    return Response(
        content=await service.export_data(body),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="data.html"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/model-interactions")
async def interactions(body: DiagramSource, service: ReadDiagram) -> ModelInteractions:
    """Read systems, interfaces and calls from the selected authorized snapshot."""
    return await service.interactions(body)


@router.post("/model-interactions/export", response_class=Response)
async def export_interactions(body: DiagramSource, service: ReadDiagram) -> Response:
    return Response(
        content=await service.export_interactions(body),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="interactions.html"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/model-view")
async def model_view(body: DiagramSelection, service: ReadDiagram) -> ModelView:
    """Render an authorized immutable snapshot without saving a chat artifact."""
    return await service.read_view(body)


@router.get("/chats/{chat_id}/diagrams")
async def messages(chat_id: UUID, service: ReadDiagram) -> tuple[UUID, ...]:
    return await service.messages(chat_id)


@router.post("/chats/{chat_id}/diagrams", status_code=201)
async def create(chat_id: UUID, body: DiagramCommand, service: ReadDiagram) -> DiagramView:
    return await service.create(chat_id, body)


@router.get("/diagrams/{message_id}")
async def diagram(message_id: UUID, service: ReadDiagram) -> DiagramView:
    result, _ = await service.get(message_id)
    return result


@router.get(
    "/diagrams/{message_id}/files/{file_format}",
    response_class=Response,
    responses={
        200: {
            "content": {
                "image/svg+xml": {"schema": {"type": "string", "format": "binary"}},
                "text/plain": {"schema": {"type": "string", "format": "binary"}},
            }
        }
    },
)
async def download(
    message_id: UUID, file_format: Literal["svg", "puml"], service: ReadDiagram
) -> Response:
    result, preview = await service.get(message_id)
    return Response(
        content=preview if file_format == "svg" else result.projection.puml,
        media_type="image/svg+xml" if file_format == "svg" else "text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'inline; filename="view-{result.projection.view_id}-{message_id}.{file_format}"',
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
