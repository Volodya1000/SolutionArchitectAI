from uuid import UUID

from dishka import AsyncContainer
from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Request
from fastapi.exceptions import RequestValidationError

from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.application.services.requirement_refinement_service import (
    RequirementRefinementService,
)
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.application.services.task_conversation_services import (
    TaskConversationFactory,
    TaskConversationServices,
)


async def _services(request: Request) -> TaskConversationServices:
    try:
        task_id: UUID = UUID(str(request.path_params["task_id"]))
    except ValueError:
        raise RequestValidationError(
            [
                {
                    "type": "uuid_parsing",
                    "loc": ("path", "task_id"),
                    "msg": "Input should be a valid UUID",
                    "input": request.path_params["task_id"],
                }
            ]
        ) from None
    container: AsyncContainer = request.state.dishka_container
    factory: TaskConversationFactory = await container.get(TaskConversationFactory)
    return await factory.for_task(
        task_id,
        write=request.method not in {"GET", "HEAD", "OPTIONS"},
    )


@inject
async def chat_service(request: Request, legacy: FromDishka[ChatService]) -> ChatService:
    return (await _services(request)).chat if "task_id" in request.path_params else legacy


@inject
async def document_service(
    request: Request,
    legacy: FromDishka[DocumentService],
) -> DocumentService:
    return (await _services(request)).documents if "task_id" in request.path_params else legacy


@inject
async def extraction_service(
    request: Request,
    legacy: FromDishka[RequirementsExtractionService],
) -> RequirementsExtractionService:
    return (await _services(request)).extractions if "task_id" in request.path_params else legacy


@inject
async def extraction_retry_service(
    request: Request, legacy: FromDishka[ExtractionRetryService]
) -> ExtractionRetryService:
    return (
        (await _services(request)).extraction_retries
        if "task_id" in request.path_params
        else legacy
    )


@inject
async def clarification_service(
    request: Request,
    legacy: FromDishka[ClarificationService],
) -> ClarificationService:
    return (await _services(request)).clarifications if "task_id" in request.path_params else legacy


@inject
async def discussion_service(
    request: Request,
    legacy: FromDishka[DiscussionService],
) -> DiscussionService:
    return (await _services(request)).discussions if "task_id" in request.path_params else legacy


async def task_scope(task_id: UUID) -> None:
    """Declare and validate the explicit task path parameter in OpenAPI."""
    del task_id


@inject
async def addendum_service(
    request: Request, legacy: FromDishka[BrdAddendumService]
) -> BrdAddendumService:
    return (await _services(request)).addendums if "task_id" in request.path_params else legacy


@inject
async def answer_reviews(
    request: Request, legacy: FromDishka[AnswerReviewService]
) -> AnswerReviewService:
    return (await _services(request)).answer_reviews if "task_id" in request.path_params else legacy


@inject
async def requirement_briefs(
    request: Request, legacy: FromDishka[RequirementBriefService]
) -> RequirementBriefService:
    return (
        (await _services(request)).requirement_briefs
        if "task_id" in request.path_params
        else legacy
    )


@inject
async def requirement_refinements(
    request: Request, legacy: FromDishka[RequirementRefinementService]
) -> RequirementRefinementService:
    return (
        (await _services(request)).requirement_refinements
        if "task_id" in request.path_params
        else legacy
    )
