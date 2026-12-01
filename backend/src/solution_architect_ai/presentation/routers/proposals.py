from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka, inject
from fastapi import APIRouter, Depends

from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalCommand,
    ProposalView,
    StartProposal,
)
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
router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["Architecture proposals"], route_class=DishkaRoute
)


@router.get("/chats/{chat_id}/proposal-choices")
async def choices(chat_id: UUID, service: ReadProposal) -> ProposalChoices:
    return await service.choices(chat_id)


@router.get("/chats/{chat_id}/proposals")
async def messages(chat_id: UUID, service: ReadProposal) -> tuple[UUID, ...]:
    return await service.messages(chat_id)


@router.post("/chats/{chat_id}/proposals", status_code=202)
async def start(chat_id: UUID, body: StartProposal, service: WriteProposal) -> ProposalView:
    return await service.start(chat_id, body)


@router.get("/proposals/{proposal_id}")
async def get(proposal_id: UUID, service: ReadProposal) -> ProposalView:
    return await service.get(proposal_id)


@router.post("/proposals/{proposal_id}/reject")
async def reject(proposal_id: UUID, body: ProposalCommand, service: WriteProposal) -> ProposalView:
    return await service.decide(proposal_id, "reject", body)


@router.post("/proposals/{proposal_id}/cancel")
async def cancel(proposal_id: UUID, body: ProposalCommand, service: WriteProposal) -> ProposalView:
    return await service.decide(proposal_id, "cancel", body)
