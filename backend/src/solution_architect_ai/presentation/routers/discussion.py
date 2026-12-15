from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Depends

from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerAction,
    AnswerEvent,
    AnswerReview,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.discussion_models import (
    CreateDiscussion,
    DiscussionView,
)
from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.presentation.api_models import ReviewFailure
from solution_architect_ai.presentation.dependencies.conversations import (
    answer_reviews,
    discussion_service,
    task_scope,
)

routes: APIRouter = APIRouter(route_class=DishkaRoute)


@routes.post("/discussions", status_code=201)
async def create(
    body: CreateDiscussion, service: Annotated[DiscussionService, Depends(discussion_service)]
) -> ChatView:
    return await service.create(body)


@routes.get("/chats/{chat_id}/discussion")
async def subject(
    chat_id: UUID, service: Annotated[DiscussionService, Depends(discussion_service)]
) -> DiscussionView | None:
    return await service.get(chat_id)


@routes.get("/chats/{chat_id}/discussion/clarifications")
async def clarifications(
    chat_id: UUID, service: Annotated[DiscussionService, Depends(discussion_service)]
) -> ClarificationView | None:
    return await service.get_clarifications(chat_id)


@routes.get("/discussion-operations/{operation_id}")
async def operation(
    operation_id: UUID, service: Annotated[DiscussionService, Depends(discussion_service)]
) -> ChatView:
    return await service.operation(operation_id)


@routes.get("/chats/{chat_id}/answer-review")
async def review(
    chat_id: UUID, service: Annotated[AnswerReviewService, Depends(answer_reviews)]
) -> AnswerReview:
    return await service.get(chat_id)


@routes.post("/chats/{chat_id}/answer-review", responses={409: {"model": ReviewFailure}})
async def review_action(
    chat_id: UUID,
    body: AnswerAction,
    service: Annotated[AnswerReviewService, Depends(answer_reviews)],
) -> AnswerEvent:
    return await service.execute(chat_id, body)


router: APIRouter = APIRouter(prefix="/api", route_class=DishkaRoute)
router.include_router(routes)
scoped_router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", dependencies=[Depends(task_scope)], route_class=DishkaRoute
)
scoped_router.include_router(routes)
