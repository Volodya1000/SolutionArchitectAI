from http import HTTPStatus
from typing import Final

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
from solution_architect_ai.application.errors.chat_errors import (
    ChatError,
    Conflict,
    DiscussionStateConflict,
    Missing,
    StoredDataCorrupt,
)
from solution_architect_ai.application.errors.clarification_errors import (
    ClarificationConflict,
    PermissionDenied,
)
from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.errors.proposal_errors import ProposalReasonRequired
from solution_architect_ai.application.errors.review_errors import ReviewGenerationFailure
from solution_architect_ai.presentation.api_models import APIError, DocumentErrorView, DraftFailure

_ERROR_STATUSES: Final[dict[DocumentErrorCode, HTTPStatus]] = {
    DocumentErrorCode.UNSUPPORTED_FORMAT: HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
    DocumentErrorCode.INVALID_MIME: HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
    DocumentErrorCode.TOO_LARGE: HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
    DocumentErrorCode.MISSING_FILE: HTTPStatus.NOT_FOUND,
    DocumentErrorCode.CORRUPT_FILE: HTTPStatus.CONFLICT,
    DocumentErrorCode.CORRUPT_PARSE: HTTPStatus.CONFLICT,
    DocumentErrorCode.CORRUPT_METADATA: HTTPStatus.INTERNAL_SERVER_ERROR,
    DocumentErrorCode.FILE_CONFLICT: HTTPStatus.CONFLICT,
    DocumentErrorCode.ARCHIVED: HTTPStatus.CONFLICT,
    DocumentErrorCode.STORAGE_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,
}


async def document_error(_request: Request, error: Exception) -> JSONResponse:
    code: DocumentErrorCode = (
        error.code if isinstance(error, DocumentFailure) else DocumentErrorCode.STORAGE_UNAVAILABLE
    )
    status: HTTPStatus = _ERROR_STATUSES.get(code, HTTPStatus.UNPROCESSABLE_ENTITY)
    return JSONResponse(status_code=status, content=DocumentErrorView(code=code.value).model_dump())


async def chat_error(_request: Request, error: Exception) -> JSONResponse:
    if isinstance(error, ReviewGenerationFailure):
        return conflict_response(error)
    if isinstance(error, StoredDataCorrupt):
        return JSONResponse(status_code=500, content={"code": "stored_data_corrupt"})
    if isinstance(error, PermissionDenied):
        return JSONResponse(status_code=403, content={"code": "permission_denied"})
    if isinstance(
        error,
        (
            ClarificationConflict,
            BrdAddendumConflict,
            DiscussionStateConflict,
            ExtractionRetryConflict,
        ),
    ):
        return JSONResponse(status_code=409, content={"code": error.code})
    if isinstance(error, (Missing, Conflict)):
        return conflict_response(error)
    return JSONResponse(
        status_code=HTTPStatus.SERVICE_UNAVAILABLE,
        content=APIError(code="database_unavailable").model_dump(),
    )


def conflict_response(error: Missing | Conflict) -> JSONResponse:
    if isinstance(error, ReviewGenerationFailure):
        return JSONResponse(
            status_code=409,
            content={
                "code": error.code,
                "available_tokens": error.context_size.available if error.context_size else None,
                "estimated_tokens": error.context_size.estimated if error.context_size else None,
            },
        )
    return JSONResponse(
        status_code=HTTPStatus.NOT_FOUND if isinstance(error, Missing) else HTTPStatus.CONFLICT,
        content=APIError(
            code="not_found" if isinstance(error, Missing) else "conflict"
        ).model_dump(),
    )


async def architecture_error(_request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, ArchitectureFailure):
        raise TypeError("Expected ArchitectureFailure")
    return JSONResponse(
        status_code=(
            HTTPStatus.UNPROCESSABLE_ENTITY
            if isinstance(error, ProposalReasonRequired)
            else error.status_code
        ),
        content=DraftFailure(code=error.code, message=str(error)).model_dump(),
    )


async def extraction_error(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"code": "stored_extraction_corrupt"})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ChatError, chat_error)
    app.add_exception_handler(ArchitectureFailure, architecture_error)
    app.add_exception_handler(DocumentFailure, document_error)
    app.add_exception_handler(StoredExtractionCorrupt, extraction_error)
