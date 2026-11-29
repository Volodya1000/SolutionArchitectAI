from collections.abc import AsyncGenerator, Awaitable
from contextlib import closing
from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends

from solution_architect_ai.application.protocols.architecture_protocols import (
    TaskArchitectureAnalysisFactory,
    TaskArchitectureFactory,
)
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService


@inject
async def read_architecture_service(
    task_id: UUID, factory: FromDishka[TaskArchitectureFactory]
) -> AsyncGenerator[Awaitable[ArchitectureService]]:
    # Authorize after endpoint input validation, preserving the existing 422 precedence.
    # Close the unawaited coroutine when validation prevents the endpoint from running.
    service: Awaitable[ArchitectureService]
    with closing(factory.for_task(task_id)) as service:
        yield service


@inject
async def write_architecture_service(
    task_id: UUID, factory: FromDishka[TaskArchitectureFactory]
) -> AsyncGenerator[Awaitable[ArchitectureService]]:
    service: Awaitable[ArchitectureService]
    with closing(factory.for_task(task_id, write=True)) as service:
        yield service


@inject
async def read_architecture_analysis_service(
    task_id: UUID, factory: FromDishka[TaskArchitectureAnalysisFactory]
) -> AsyncGenerator[Awaitable[ArchitectureAnalysisService]]:
    service: Awaitable[ArchitectureAnalysisService]
    with closing(factory.analysis_for_task(task_id)) as service:
        yield service


@inject
async def write_architecture_analysis_service(
    task_id: UUID, factory: FromDishka[TaskArchitectureAnalysisFactory]
) -> AsyncGenerator[Awaitable[ArchitectureAnalysisService]]:
    service: Awaitable[ArchitectureAnalysisService]
    with closing(factory.analysis_for_task(task_id, write=True)) as service:
        yield service


ReadArchitecture = Annotated[Awaitable[ArchitectureService], Depends(read_architecture_service)]
WriteArchitecture = Annotated[Awaitable[ArchitectureService], Depends(write_architecture_service)]
ReadArchitectureAnalysis = Annotated[
    Awaitable[ArchitectureAnalysisService], Depends(read_architecture_analysis_service)
]
WriteArchitectureAnalysis = Annotated[
    Awaitable[ArchitectureAnalysisService], Depends(write_architecture_analysis_service)
]
