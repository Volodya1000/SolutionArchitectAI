from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends, Query

from solution_architect_ai.application.models.inbound.architecture_history_models import (
    AcceptDraftBase,
    ArtifactKind,
    SourcePart,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    InitializeArchitecture,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import GitSha
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.draft_base_service import DraftBaseService
from solution_architect_ai.presentation.dependencies.architecture import AuthorizedCommand

type PublicationCommand = tuple[
    UUID, AuthorizedCommand[ArchitecturePublicationService, PublishDraft]
]
type PublicationOperation = tuple[ArchitecturePublicationService, UUID]
type PublicationReview = tuple[ArchitecturePublicationService, UUID, int, GitSha]
type HistoryRevision = tuple[ArchitectureHistoryService, GitSha]
type HistoryDiff = tuple[ArchitectureHistoryService, GitSha, GitSha]
type HistoryArtifact = tuple[ArchitectureHistoryService, GitSha, ArtifactKind]
type BaseReview = tuple[DraftBaseService, GitSha]
type RevisionSource = tuple[ArchitectureHistoryService, GitSha, UUID, SourcePart]
type DraftSource = tuple[ArchitectureHistoryService, int, UUID, SourcePart]


@inject
async def write_initialization(
    task_id: UUID,
    body: InitializeArchitecture,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> AuthorizedCommand[ArchitecturePublicationService, InitializeArchitecture]:
    service: ArchitecturePublicationService = await factory.publication_for_task(
        task_id, write=True
    )
    return AuthorizedCommand(service, body)


@inject
async def read_history(
    task_id: UUID, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> ArchitectureHistoryService:
    return await factory.history_for_task(task_id)


@inject
async def write_publication(
    task_id: UUID, body: PublishDraft, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> PublicationCommand:
    service: ArchitecturePublicationService = await factory.publication_for_task(
        task_id, write=True
    )
    return task_id, AuthorizedCommand(service, body)


@inject
async def read_operation(
    task_id: UUID, operation_id: UUID, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> PublicationOperation:
    service: ArchitecturePublicationService = await factory.publication_for_task(task_id)
    return service, operation_id


@inject
async def read_publication_review(
    task_id: UUID,
    draft_version: Annotated[int, Query(ge=1)],
    head: GitSha,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> PublicationReview:
    service: ArchitecturePublicationService = await factory.publication_for_task(task_id)
    return service, task_id, draft_version, head


@inject
async def read_revision(
    task_id: UUID, sha: GitSha, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> HistoryRevision:
    service: ArchitectureHistoryService = await factory.history_for_task(task_id)
    return service, sha


@inject
async def read_diff(
    task_id: UUID,
    from_sha: Annotated[GitSha, Query(alias="from")],
    to: GitSha,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> HistoryDiff:
    service: ArchitectureHistoryService = await factory.history_for_task(task_id)
    return service, from_sha, to


@inject
async def read_artifact(
    task_id: UUID,
    sha: GitSha,
    artifact: ArtifactKind,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> HistoryArtifact:
    service: ArchitectureHistoryService = await factory.history_for_task(task_id)
    return service, sha, artifact


@inject
async def read_base_review(
    task_id: UUID, head: GitSha, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> BaseReview:
    service: DraftBaseService = await factory.base_for_task(task_id)
    return service, head


@inject
async def write_base_acceptance(
    task_id: UUID, body: AcceptDraftBase, factory: FromDishka[TaskArchitecturePublicationFactory]
) -> AuthorizedCommand[DraftBaseService, AcceptDraftBase]:
    service: DraftBaseService = await factory.base_for_task(task_id, write=True)
    return AuthorizedCommand(service, body)


@inject
async def read_revision_source(
    task_id: UUID,
    sha: GitSha,
    source_id: UUID,
    part: SourcePart,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> RevisionSource:
    service: ArchitectureHistoryService = await factory.history_for_task(task_id)
    return service, sha, source_id, part


@inject
async def read_draft_source(
    task_id: UUID,
    version: int,
    source_id: UUID,
    part: SourcePart,
    factory: FromDishka[TaskArchitecturePublicationFactory],
) -> DraftSource:
    service: ArchitectureHistoryService = await factory.history_for_task(task_id)
    return service, version, source_id, part


WriteInitialization = Annotated[
    AuthorizedCommand[ArchitecturePublicationService, InitializeArchitecture],
    Depends(write_initialization),
]
ReadHistory = Annotated[ArchitectureHistoryService, Depends(read_history)]
WritePublication = Annotated[PublicationCommand, Depends(write_publication)]
ReadOperation = Annotated[PublicationOperation, Depends(read_operation)]
ReadPublicationReview = Annotated[PublicationReview, Depends(read_publication_review)]
ReadRevision = Annotated[HistoryRevision, Depends(read_revision)]
ReadDiff = Annotated[HistoryDiff, Depends(read_diff)]
ReadArtifact = Annotated[HistoryArtifact, Depends(read_artifact)]
ReadBaseReview = Annotated[BaseReview, Depends(read_base_review)]
WriteBaseAcceptance = Annotated[
    AuthorizedCommand[DraftBaseService, AcceptDraftBase], Depends(write_base_acceptance)
]
ReadRevisionSource = Annotated[RevisionSource, Depends(read_revision_source)]
ReadDraftSource = Annotated[DraftSource, Depends(read_draft_source)]
