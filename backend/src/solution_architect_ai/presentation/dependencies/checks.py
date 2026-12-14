from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends

from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskCheckFactory,
)
from solution_architect_ai.application.services.check_service import CheckService


@inject
async def read_checks(task_id: UUID, factory: FromDishka[TaskCheckFactory]) -> CheckService:
    return await factory.checks_for_task(task_id)


@inject
async def write_checks(task_id: UUID, factory: FromDishka[TaskCheckFactory]) -> CheckService:
    return await factory.checks_for_task(task_id, write=True)


ReadChecks = Annotated[CheckService, Depends(read_checks)]
WriteChecks = Annotated[CheckService, Depends(write_checks)]
