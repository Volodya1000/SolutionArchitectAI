from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute
from fastapi import APIRouter

from solution_architect_ai.application.models.inbound.applicability_models import (
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.first_design import (
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalChoices,
    ProposalCommand,
    ProposalIndexItem,
    ProposalProgress,
    ProposalReceipt,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.presentation.dependencies.proposals import ReadProposal, WriteProposal

router: APIRouter = APIRouter(
    prefix="/api/tasks/{task_id}", tags=["Architecture proposals"], route_class=DishkaRoute
)


@router.get("/proposals")
async def index(service: ReadProposal) -> tuple[ProposalIndexItem, ...]:
    return await service.index()


@router.get("/chats/{chat_id}/proposal-choices")
async def choices(chat_id: UUID, service: ReadProposal) -> ProposalChoices:
    return await service.choices(chat_id)


@router.get("/chats/{chat_id}/proposals")
async def messages(chat_id: UUID, service: ReadProposal) -> tuple[UUID, ...]:
    return await service.messages(chat_id)


@router.post("/chats/{chat_id}/proposals", status_code=202)
async def start(
    chat_id: UUID, body: StartProposal | StartFirstDesign | StartDialogue, service: WriteProposal
) -> ProposalReceipt:
    return await service.start(chat_id, body)


@router.get("/proposals/{proposal_id}/status")
async def progress(proposal_id: UUID, service: ReadProposal) -> ProposalProgress:
    return await service.progress(proposal_id)


@router.get("/proposals/{proposal_id}")
async def get(proposal_id: UUID, service: ReadProposal) -> ProposalView:
    return await service.get(proposal_id)


@router.post("/proposals/{proposal_id}/reject")
async def reject(
    proposal_id: UUID, body: ProposalCommand, service: WriteProposal
) -> ProposalReceipt:
    return await service.decide(proposal_id, ProposalAction.REJECT, body)


@router.get("/proposals/{proposal_id}/applicability")
async def applicability(proposal_id: UUID, service: ReadProposal) -> ApplicabilityView:
    return await service.applicability(proposal_id)


@router.post("/proposals/{proposal_id}/applicability")
async def confirm_applicability(
    proposal_id: UUID, body: ConfirmApplicability, service: WriteProposal
) -> ProposalView:
    return await service.confirm_applicability(proposal_id, body)


@router.post("/proposals/{proposal_id}/accept")
async def accept(proposal_id: UUID, body: ProposalCommand, service: WriteProposal) -> ProposalView:
    return await service.accept(proposal_id, body)


@router.post("/proposals/{proposal_id}/cancel")
async def cancel(
    proposal_id: UUID, body: ProposalCommand, service: WriteProposal
) -> ProposalReceipt:
    return await service.decide(proposal_id, ProposalAction.CANCEL, body)
