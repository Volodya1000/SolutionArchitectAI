from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends

from solution_architect_ai.application.protocols.inbound.proposal_protocols import (
    TaskProposalFactory,
)
from solution_architect_ai.application.services.proposal_service import ProposalService


@inject
async def read_proposal_service(
    task_id: UUID, factory: FromDishka[TaskProposalFactory]
) -> ProposalService:
    return await factory.for_task(task_id)


@inject
async def write_proposal_service(
    task_id: UUID, factory: FromDishka[TaskProposalFactory]
) -> ProposalService:
    return await factory.for_task(task_id, write=True)


ReadProposal = Annotated[ProposalService, Depends(read_proposal_service)]
WriteProposal = Annotated[ProposalService, Depends(write_proposal_service)]
