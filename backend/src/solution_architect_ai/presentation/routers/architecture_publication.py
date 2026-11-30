from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    AcceptDraftBase,
    ArtifactKind,
    DraftBaseReview,
    GitArtifactView,
    RevisionView,
    SourceContent,
    SourcePart,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.publication_models import (
    InitializeArchitecture,
    OperationView,
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import (
    GitSha,
    TaskArchitectureStatus,
    TaskBinding,
)
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["Architecture publication"], route_class=DishkaRoute
)


@router.post("/architecture/initialize")
async def initialize(
    task_id: UUID,
    body: InitializeArchitecture,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> TaskBinding:
    return await (await factory.publication_for_task(task_id)).initialize(body.operation_id)


@router.get("/architecture")
async def status(
    task_id: UUID, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> TaskArchitectureStatus:
    return await (await factory.history_for_task(task_id)).status()


@router.post("/architecture/publications", response_model=PublicationResult | OperationView)
async def publish(
    task_id: UUID, body: PublishDraft, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> PublicationResult | Response:
    service: ArchitecturePublicationService = await factory.publication_for_task(task_id)
    try:
        return await service.publish(task_id, body)
    except ArchitectureFailure as error:
        if error.code != "publication_pending":
            raise
        operation: OperationView = await service.get_operation(body.operation_id)
        return JSONResponse(status_code=202, content=operation.model_dump(mode="json"))
    except StorageUnavailable:
        return JSONResponse(
            status_code=503,
            content={
                "code": "database_unavailable",
                "operation_id": str(body.operation_id),
                "operation_url": f"/api/tasks/{task_id}/architecture/operations/{body.operation_id}",
            },
        )


@router.get("/architecture/operations/{operation_id}")
async def get_operation(
    task_id: UUID, operation_id: UUID, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> OperationView:
    return await (await factory.publication_for_task(task_id)).get_operation(operation_id)


@router.get("/architecture/revisions/{sha}")
async def revision(
    task_id: UUID, sha: GitSha, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> RevisionView:
    return await (await factory.history_for_task(task_id)).read_revision(sha)


@router.get("/architecture/diff")
async def diff(
    task_id: UUID,
    from_sha: Annotated[GitSha, Query(alias="from")],
    to: GitSha,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> ModelDiff:
    return await (await factory.history_for_task(task_id)).diff(from_sha, to)


@router.get("/architecture/revisions/{sha}/artifacts/{artifact}")
async def get_artifact(
    task_id: UUID,
    sha: GitSha,
    artifact: ArtifactKind,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> GitArtifactView:
    return await (await factory.history_for_task(task_id)).artifact(sha, artifact)


@router.get("/architecture-draft/base-review")
async def base_review(
    task_id: UUID, head: GitSha, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> DraftBaseReview:
    return await (await factory.base_for_task(task_id)).review(head)


@router.post("/architecture-draft/accept-base")
async def accept_base(
    task_id: UUID, body: AcceptDraftBase, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> DraftView:
    return await (await factory.base_for_task(task_id)).accept(body)


def source_response(
    result: DocumentVersionView | StoredParse | SourceContent,
) -> DocumentVersionView | StoredParse | Response:
    if isinstance(result, SourceContent):
        return Response(
            content=result.content,
            media_type=result.metadata.mime_type,
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(result.metadata.original_name, safe='')}"
            },
        )
    return result


@router.get(
    "/architecture/revisions/{sha}/sources/{source_id}/{part}",
    response_model=DocumentVersionView | StoredParse,
)
async def revision_source(
    task_id: UUID,
    sha: GitSha,
    source_id: UUID,
    part: SourcePart,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> DocumentVersionView | StoredParse | Response:
    return source_response(
        await (await factory.history_for_task(task_id)).revision_source(sha, source_id, part)
    )


@router.get(
    "/architecture-draft/revisions/{version}/sources/{source_id}/{part}",
    response_model=DocumentVersionView | StoredParse,
)
async def draft_source(
    task_id: UUID,
    version: int,
    source_id: UUID,
    part: SourcePart,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> DocumentVersionView | StoredParse | Response:
    return source_response(
        await (await factory.history_for_task(task_id)).draft_source(version, source_id, part)
    )
