from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends, Query

from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.architecture_dto import EditDraft, ImportDraft
from solution_architect_ai.application.models.inbound.catalog_models import ImportCatalog
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitectureAnalysisFactory,
    TaskArchitectureFactory,
)
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService


@dataclass(frozen=True, slots=True)
class AuthorizedCommand[Service, Command]:
    service: Service
    body: Command


@dataclass(frozen=True, slots=True)
class ArchitectureRevisionRequest:
    service: ArchitectureService
    version: int


@dataclass(frozen=True, slots=True)
class ArchitectureProjectionRequest:
    service: ArchitectureService
    view_id: UUID
    version: int | None


@dataclass(frozen=True, slots=True)
class AnalysisArtifactRequest:
    service: ArchitectureAnalysisService
    run_id: UUID
    artifact: Literal["A-01", "A-06", "A-07"]
    cycle: int


@inject
async def read_architecture_service(
    task_id: UUID, factory: FromDishka[TaskArchitectureFactory]
) -> ArchitectureService:
    return await factory.for_task(task_id)


@inject
async def write_draft_import(
    task_id: UUID, body: ImportDraft, factory: FromDishka[TaskArchitectureFactory]
) -> AuthorizedCommand[ArchitectureService, ImportDraft]:
    service: ArchitectureService = await factory.for_task(task_id, write=True)
    return AuthorizedCommand(service, body)


@inject
async def write_catalog_import(
    task_id: UUID, body: ImportCatalog, factory: FromDishka[TaskArchitectureFactory]
) -> AuthorizedCommand[ArchitectureService, ImportCatalog]:
    service: ArchitectureService = await factory.for_task(task_id, write=True)
    return AuthorizedCommand(service, body)


@inject
async def write_draft_edit(
    task_id: UUID, body: EditDraft, factory: FromDishka[TaskArchitectureFactory]
) -> AuthorizedCommand[ArchitectureService, EditDraft]:
    service: ArchitectureService = await factory.for_task(task_id, write=True)
    return AuthorizedCommand(service, body)


@inject
async def read_draft_revision(
    task_id: UUID, version: int, factory: FromDishka[TaskArchitectureFactory]
) -> ArchitectureRevisionRequest:
    service: ArchitectureService = await factory.for_task(task_id)
    return ArchitectureRevisionRequest(service, version)


@inject
async def read_draft_projection(
    task_id: UUID,
    view_id: UUID,
    factory: FromDishka[TaskArchitectureFactory],
    version: Annotated[int | None, Query(ge=1)] = None,
) -> ArchitectureProjectionRequest:
    service: ArchitectureService = await factory.for_task(task_id)
    return ArchitectureProjectionRequest(service, view_id, version)


@inject
async def write_analysis_import(
    task_id: UUID, body: ImportAnalysis, factory: FromDishka[TaskArchitectureAnalysisFactory]
) -> AuthorizedCommand[ArchitectureAnalysisService, ImportAnalysis]:
    service: ArchitectureAnalysisService = await factory.analysis_for_task(task_id, write=True)
    return AuthorizedCommand(service, body)


@inject
async def read_analysis_artifact(
    task_id: UUID,
    run_id: UUID,
    artifact: Literal["A-01", "A-06", "A-07"],
    factory: FromDishka[TaskArchitectureAnalysisFactory],
    cycle: Annotated[int, Query(ge=0)] = 0,
) -> AnalysisArtifactRequest:
    service: ArchitectureAnalysisService = await factory.analysis_for_task(task_id)
    return AnalysisArtifactRequest(service, run_id, artifact, cycle)


ReadArchitecture = Annotated[ArchitectureService, Depends(read_architecture_service)]
WriteDraftImport = Annotated[
    AuthorizedCommand[ArchitectureService, ImportDraft], Depends(write_draft_import)
]
WriteCatalogImport = Annotated[
    AuthorizedCommand[ArchitectureService, ImportCatalog], Depends(write_catalog_import)
]
WriteDraftEdit = Annotated[
    AuthorizedCommand[ArchitectureService, EditDraft], Depends(write_draft_edit)
]
ReadDraftRevision = Annotated[ArchitectureRevisionRequest, Depends(read_draft_revision)]
ReadDraftProjection = Annotated[ArchitectureProjectionRequest, Depends(read_draft_projection)]
WriteAnalysisImport = Annotated[
    AuthorizedCommand[ArchitectureAnalysisService, ImportAnalysis], Depends(write_analysis_import)
]
ReadAnalysisArtifact = Annotated[AnalysisArtifactRequest, Depends(read_analysis_artifact)]
