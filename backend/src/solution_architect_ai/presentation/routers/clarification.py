from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Depends

from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationView,
    CommandResult,
    DecisionResult,
    ResolveAssumption,
    ResumeRun,
)
from solution_architect_ai.application.models.inbound.mitigation_review import (
    MitigationCommand,
    MitigationEvent,
    MitigationReview,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.presentation.dependencies.conversations import (
    clarification_service,
    task_scope,
)

routes: APIRouter = APIRouter(route_class=DishkaRoute)


@routes.get("/extractions/{run_id}/clarifications")
async def clarifications(
    run_id: UUID, service: Annotated[ClarificationService, Depends(clarification_service)]
) -> ClarificationView:
    return await service.get(run_id)


@routes.post("/extractions/{run_id}/questions/{question_id}/answers")
async def answer(
    run_id: UUID,
    question_id: UUID,
    body: AnswerClarification,
    service: Annotated[ClarificationService, Depends(clarification_service)],
) -> DecisionResult:
    return await service.answer(run_id, question_id, body)


@routes.post("/extractions/{run_id}/resume")
async def resume(
    run_id: UUID,
    body: ResumeRun,
    service: Annotated[ClarificationService, Depends(clarification_service)],
) -> CommandResult:
    return await service.resume(run_id, body)


@routes.post("/assumptions/{assumption_id}/resolve")
async def resolve(
    assumption_id: UUID,
    body: ResolveAssumption,
    service: Annotated[ClarificationService, Depends(clarification_service)],
) -> DecisionResult:
    return await service.resolve(assumption_id, body)


@routes.get("/clarification-operations/{operation_id}")
async def operation(
    operation_id: UUID, service: Annotated[ClarificationService, Depends(clarification_service)]
) -> DecisionResult | CommandResult:
    return await service.operation(operation_id)


@routes.get("/risks/{risk_id}/mitigation-review")
async def mitigation_review(
    risk_id: UUID,
    service: Annotated[ClarificationService, Depends(clarification_service)],
) -> MitigationReview:
    return await service.mitigation_review(risk_id)


@routes.post("/risks/{risk_id}/mitigation-review")
async def review_mitigation(
    risk_id: UUID,
    body: MitigationCommand,
    service: Annotated[ClarificationService, Depends(clarification_service)],
) -> MitigationEvent:
    return await service.review_mitigation(risk_id, body)


router: APIRouter = APIRouter(prefix="/api", route_class=DishkaRoute)
router.include_router(routes)
scoped_router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", dependencies=[Depends(task_scope)], route_class=DishkaRoute
)
scoped_router.include_router(routes)
