from typing import Annotated, Final
from urllib.parse import quote
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    BrdAddendumView,
    PrepareBrdAddendum,
    PreparedBrdAddendum,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    AttachDocument,
    DocumentVersionView,
    DocumentView,
    UploadDocument,
    UploadOperationView,
)
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.presentation.dependencies.conversations import (
    addendum_service,
    document_service,
    task_scope,
)

routes: APIRouter = APIRouter(route_class=DishkaRoute)
_DOCUMENT_MEDIA_TYPES: Final[tuple[str, ...]] = (
    "text/plain",
    "text/markdown",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/octet-stream",
)
_UPLOAD_BODY: Final[dict[str, object]] = {
    "requestBody": {
        "required": True,
        "content": {
            mime: {"schema": {"type": "string", "format": "binary"}}
            for mime in _DOCUMENT_MEDIA_TYPES
        },
    },
}


@routes.get("/documents")
async def documents(
    service: Annotated[DocumentService, Depends(document_service)],
) -> list[DocumentView]:
    return await service.list_documents()


@routes.post("/documents", status_code=201, openapi_extra=_UPLOAD_BODY)
async def upload(
    request: Request,
    operation_id: UUID,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    service: Annotated[DocumentService, Depends(document_service)],
) -> DocumentVersionView:
    command: UploadDocument = UploadDocument(
        operation_id=operation_id,
        filename=filename,
        mime_type=request.headers.get("content-type", ""),
    )
    return await service.upload(command, request.stream())


@routes.post("/documents/{file_id}/versions", status_code=201, openapi_extra=_UPLOAD_BODY)
async def upload_version(
    file_id: UUID,
    request: Request,
    operation_id: UUID,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    service: Annotated[DocumentService, Depends(document_service)],
) -> DocumentVersionView:
    command: UploadDocument = UploadDocument(
        operation_id=operation_id,
        file_id=file_id,
        filename=filename,
        mime_type=request.headers.get("content-type", ""),
    )
    return await service.upload(command, request.stream())


@routes.get("/documents/{file_id}/versions")
async def list_versions(
    file_id: UUID, service: Annotated[DocumentService, Depends(document_service)]
) -> list[DocumentVersionView]:
    return await service.list_versions(file_id)


@routes.get("/document-versions/{version_id}")
async def get_version(
    version_id: UUID, service: Annotated[DocumentService, Depends(document_service)]
) -> DocumentVersionView:
    return await service.get_version(version_id)


@routes.get(
    "/document-versions/{version_id}/content",
    response_class=Response,
    responses={
        200: {
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in _DOCUMENT_MEDIA_TYPES
            },
            "headers": {
                "Content-Disposition": {"schema": {"type": "string"}},
                "ETag": {"schema": {"type": "string"}},
                "X-Content-Type-Options": {"schema": {"type": "string", "const": "nosniff"}},
            },
        }
    },
)
async def content(
    version_id: UUID, service: Annotated[DocumentService, Depends(document_service)]
) -> Response:
    metadata: DocumentVersionView = await service.get_version(version_id)
    data: bytes = await service.read(version_id)
    return Response(
        data,
        media_type=metadata.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(metadata.original_name)}",
            "X-Content-Type-Options": "nosniff",
            "ETag": f'"{metadata.sha256}"',
        },
    )


@routes.get("/document-versions/{version_id}/parsed")
async def get_parsed_document(
    version_id: UUID, service: Annotated[DocumentService, Depends(document_service)]
) -> ParsedDocument:
    return await service.get_parsed_document(version_id)


@routes.get("/document-uploads/{operation_id}")
async def get_upload_operation(
    operation_id: UUID, service: Annotated[DocumentService, Depends(document_service)]
) -> UploadOperationView:
    return await service.get_upload_operation(operation_id)


@routes.post("/document-uploads/recover")
async def recover(
    service: Annotated[DocumentService, Depends(document_service)],
) -> list[UploadOperationView]:
    return await service.recover_uploads()


@routes.post("/messages/{message_id}/document-versions")
async def attach_document(
    message_id: UUID,
    body: AttachDocument,
    service: Annotated[DocumentService, Depends(document_service)],
) -> DocumentVersionView:
    return await service.attach_document(message_id, body.version_id)


@routes.get("/messages/{message_id}/document-versions")
async def list_attachments(
    message_id: UUID, service: Annotated[DocumentService, Depends(document_service)]
) -> list[DocumentVersionView]:
    return await service.list_attachments(message_id)


@routes.get("/document-versions/{version_id}/addendum-sources")
async def addendum_sources(
    version_id: UUID, service: Annotated[BrdAddendumService, Depends(addendum_service)]
) -> list[AddendumBasis]:
    return await service.candidates(version_id)


@routes.post("/document-versions/{version_id}/addendum-prepare")
async def prepare_addendum(
    version_id: UUID,
    body: PrepareBrdAddendum,
    service: Annotated[BrdAddendumService, Depends(addendum_service)],
) -> PreparedBrdAddendum:
    return await service.prepare(version_id, body)


@routes.post("/document-versions/{version_id}/addendums", status_code=201)
async def save_addendum(
    version_id: UUID,
    body: SaveBrdAddendum,
    service: Annotated[BrdAddendumService, Depends(addendum_service)],
) -> BrdAddendumView:
    return await service.save(version_id, body)


@routes.get("/document-versions/{version_id}/addendums")
async def list_addendums(
    version_id: UUID, service: Annotated[BrdAddendumService, Depends(addendum_service)]
) -> list[BrdAddendumView]:
    return await service.list_addendums(version_id)


router: APIRouter = APIRouter(prefix="/api", route_class=DishkaRoute)
router.include_router(routes)
scoped_router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", dependencies=[Depends(task_scope)], route_class=DishkaRoute
)
scoped_router.include_router(routes)
