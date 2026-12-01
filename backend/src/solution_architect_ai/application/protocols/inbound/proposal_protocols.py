from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.services.proposal_service import ProposalService


class TaskProposalFactory(Protocol):
    async def for_task(self, task_id: UUID, *, write: bool = False) -> ProposalService: ...
