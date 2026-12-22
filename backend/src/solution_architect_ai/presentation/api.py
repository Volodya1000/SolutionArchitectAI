from typing import Final

from fastapi import FastAPI
from starlette.types import Lifespan

from solution_architect_ai.presentation.api_models import ApiFailure, ApiValidationFailure
from solution_architect_ai.presentation.openapi import HttpApp
from solution_architect_ai.presentation.routers.architecture import router as architecture_router
from solution_architect_ai.presentation.routers.architecture_analysis import (
    router as architecture_analysis_router,
)
from solution_architect_ai.presentation.routers.architecture_publication import (
    router as publication_router,
)
from solution_architect_ai.presentation.routers.chat import router
from solution_architect_ai.presentation.routers.chat import scoped_router as scoped_chat_router
from solution_architect_ai.presentation.routers.checks import router as check_router
from solution_architect_ai.presentation.routers.clarification import router as clarification_router
from solution_architect_ai.presentation.routers.clarification import (
    scoped_router as scoped_clarification_router,
)
from solution_architect_ai.presentation.routers.decision_memory import (
    router as decision_memory_router,
)
from solution_architect_ai.presentation.routers.diagrams import router as diagrams_router
from solution_architect_ai.presentation.routers.discussion import router as discussion_router
from solution_architect_ai.presentation.routers.discussion import (
    scoped_router as scoped_discussion_router,
)
from solution_architect_ai.presentation.routers.document import router as document_router
from solution_architect_ai.presentation.routers.document import (
    scoped_router as scoped_document_router,
)
from solution_architect_ai.presentation.routers.exports import router as exports_router
from solution_architect_ai.presentation.routers.extraction import router as extraction_router
from solution_architect_ai.presentation.routers.extraction import (
    scoped_router as scoped_extraction_router,
)
from solution_architect_ai.presentation.routers.proposals import router as proposals_router
from solution_architect_ai.presentation.routers.providers import router as provider_router
from solution_architect_ai.presentation.routers.sketches import router as sketches_router
from solution_architect_ai.presentation.routers.task import router as task_router
from solution_architect_ai.presentation.routers.task_overview import router as overview_router

_HTTP_ERRORS: Final[dict[int | str, dict[str, object]]] = {
    status: {"model": ApiFailure}
    for status in (400, 403, 404, 408, 409, 413, 414, 415, 431, 500, 502, 503, 504)
}


def create_http_app(*, lifespan: Lifespan[FastAPI] | None = None) -> FastAPI:
    app: FastAPI = HttpApp(
        title="SolutionArchitectAI",
        version="0.1.0",
        lifespan=lifespan,
        responses={**_HTTP_ERRORS, 422: {"model": ApiFailure | ApiValidationFailure}},
    )
    app.include_router(router)
    app.include_router(provider_router)
    app.include_router(document_router)
    app.include_router(extraction_router)
    app.include_router(clarification_router)
    app.include_router(discussion_router)
    app.include_router(scoped_chat_router)
    app.include_router(scoped_document_router)
    app.include_router(scoped_extraction_router)
    app.include_router(scoped_clarification_router)
    app.include_router(scoped_discussion_router)
    app.include_router(architecture_router)
    app.include_router(check_router)
    app.include_router(publication_router)
    app.include_router(architecture_analysis_router)
    app.include_router(task_router)
    app.include_router(overview_router)
    app.include_router(diagrams_router)
    app.include_router(exports_router)
    app.include_router(sketches_router)
    app.include_router(proposals_router)
    app.include_router(decision_memory_router)
    return app
