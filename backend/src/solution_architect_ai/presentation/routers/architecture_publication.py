from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    DraftBaseReview,
    GitArtifactView,
    RepositoryHistory,
    RevisionFiles,
    RevisionView,
    SourceContent,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    OperationView,
    PublicationResult,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
)
from solution_architect_ai.presentation.dependencies.publication import (
    ReadArtifact,
    ReadBaseReview,
    ReadDiff,
    ReadDraftSource,
    ReadHistory,
    ReadOperation,
    ReadPublicationReview,
    ReadRevision,
    ReadRevisionSource,
    WriteBaseAcceptance,
    WriteInitialization,
    WritePublication,
)
from solution_architect_ai.presentation.file_responses import DOCUMENT_FILE_SPEC, document_response

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["Architecture publication"], route_class=DishkaRoute
)


@router.post("/architecture/initialize")
async def initialize(request: WriteInitialization) -> TaskBinding:
    return await request.service.initialize(request.body.operation_id)


@router.get("/architecture")
async def status(service: ReadHistory) -> TaskArchitectureStatus:
    return await service.status()


@router.post("/architecture/publications", response_model=PublicationResult | OperationView)
async def publish(request: WritePublication) -> PublicationResult | Response:
    task_id, command = request
    try:
        return await command.service.publish(task_id, command.body)
    except ArchitectureFailure as error:
        if error.code != "publication_pending":
            raise
        operation: OperationView = await command.service.get_operation(command.body.operation_id)
        return JSONResponse(status_code=202, content=operation.model_dump(mode="json"))
    except StorageUnavailable:
        return JSONResponse(
            status_code=503,
            content={
                "code": "database_unavailable",
                "operation_id": str(command.body.operation_id),
                "operation_url": f"/api/tasks/{task_id}/architecture/operations/{command.body.operation_id}",
            },
        )


@router.get("/architecture/operations/{operation_id}")
async def get_operation(request: ReadOperation) -> OperationView:
    service, operation_id = request
    return await service.get_operation(operation_id)


@router.get("/architecture/publication-review")
async def publication_review(request: ReadPublicationReview) -> DraftPublicationReview:
    service, task_id, version, head = request
    return await service.review(task_id, version, head)


@router.get("/architecture/history")
async def history(service: ReadHistory) -> RepositoryHistory:
    return await service.history()


@router.get("/architecture/revisions/{sha}/files")
async def revision_files(request: ReadRevision) -> RevisionFiles:
    service, sha = request
    return await service.files(sha)


@router.get("/architecture/revisions/{sha}")
async def revision(request: ReadRevision) -> RevisionView:
    service, sha = request
    return await service.read_revision(sha)


@router.get("/architecture/diff")
async def diff(request: ReadDiff) -> ModelDiff:
    service, from_sha, to = request
    return await service.diff(from_sha, to)


@router.get("/architecture/revisions/{sha}/artifacts/{artifact}")
async def get_artifact(request: ReadArtifact) -> GitArtifactView:
    service, sha, artifact = request
    return await service.artifact(sha, artifact)


@router.get("/architecture-draft/base-review")
async def base_review(request: ReadBaseReview) -> DraftBaseReview:
    service, head = request
    return await service.review(head)


@router.post("/architecture-draft/accept-base")
async def accept_base(request: WriteBaseAcceptance) -> DraftView:
    return await request.service.accept(request.body)


def source_response(
    result: DocumentVersionView | StoredParse | SourceContent,
) -> DocumentVersionView | StoredParse | Response:
    if isinstance(result, SourceContent):
        return document_response(
            result.content, result.metadata.original_name, result.metadata.mime_type
        )
    return result


@router.get(
    "/architecture/revisions/{sha}/sources/{source_id}/{part}",
    response_model=DocumentVersionView | StoredParse,
    responses={200: DOCUMENT_FILE_SPEC},
)
async def revision_source(
    request: ReadRevisionSource,
) -> DocumentVersionView | StoredParse | Response:
    service, sha, source_id, part = request
    return source_response(await service.revision_source(sha, source_id, part))


@router.get(
    "/architecture-draft/revisions/{version}/sources/{source_id}/{part}",
    response_model=DocumentVersionView | StoredParse,
    responses={200: DOCUMENT_FILE_SPEC},
)
async def draft_source(request: ReadDraftSource) -> DocumentVersionView | StoredParse | Response:
    service, version, source_id, part = request
    return source_response(await service.draft_source(version, source_id, part))
