from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka, inject
from fastapi import APIRouter, Depends, Query

from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryDetail,
    DecisionMemoryView,
)
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskDecisionMemoryFactory,
)
from solution_architect_ai.application.services.decision_memory_service import DecisionMemoryService

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}/decision-memory", tags=["Decision memory"], route_class=DishkaRoute
)


@inject
async def read_memory(
    task_id: UUID, factory: FromDishka[TaskDecisionMemoryFactory]
) -> DecisionMemoryService:
    return await factory.memory_for_task(task_id)


ReadMemory = Annotated[DecisionMemoryService, Depends(read_memory)]


@router.get("")
async def memory(
    service: ReadMemory, version: Annotated[int | None, Query(ge=1)] = None
) -> DecisionMemoryView:
    return await service.get(version)


@router.get("/{decision_id}")
async def decision(
    decision_id: UUID, service: ReadMemory, version: Annotated[int | None, Query(ge=1)] = None
) -> DecisionMemoryDetail:
    return await service.decision(decision_id, version)
