from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import httpx

from backend.test_helpers.architecture_resources import PublicationResources
from backend.test_helpers.proposals import (
    proposal_stores,
    running_record,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalCommand
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore


@dataclass
class ProposalHttpCase:
    resources: PublicationResources
    client: httpx.AsyncClient
    chat_id: UUID
    source_root: Path

    @property
    def root(self) -> str:
        return f"/api/tasks/{self.resources.binding.task_id}"

    async def save(self, record: ProposalRecord) -> None:
        store: SqlAlchemyProposalStore
        async with proposal_stores(self.resources.sessions).open() as store:
            await store.claim(
                running_record(record),
                "1" * 64,
            )
            if record.view.status != "running":
                assert await store.finish(record)

    async def reject(self, record: ProposalRecord, command: ProposalCommand) -> httpx.Response:
        return await self.client.post(
            f"{self.root}/proposals/{record.view.proposal_id}/reject",
            json=command.model_dump(mode="json"),
        )
