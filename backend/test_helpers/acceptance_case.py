"""Shared exact acceptance scenario with real persistence and controlled source I/O."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.data_flows import data_record
from backend.test_helpers.interactions import interaction_record
from backend.test_helpers.proposal_acceptance import acceptance_record
from backend.test_helpers.proposals import proposal_stores, running_record
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance import (
    ProposalAcceptance,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
)
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.di.providers.architecture import TaskContextResolver
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
from solution_architect_ai.persistence.models import ChatRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore


class ControlledPreflight(ProposalPreflight):
    """No byte/parse claims: these tests isolate the acceptance SQL/Git boundary."""

    def __init__(
        self,
        task: ArchitectureTaskContext[ArchitectureProposalReader],
        codec: ArchitectureCodec,
        publication: PublicationRuntime,
        base: VerifiedProposalBase,
    ) -> None:
        super().__init__(task, codec, publication.repository, publication.sources)
        self.base: VerifiedProposalBase = base
        self.verified: int = 0
        self.source_error: bool = False
        self.unavailable_model_name: str | None = None

    async def verify(self, _model: ArchitectureModel) -> None:
        self.verified += 1
        if self.source_error or _model.name == self.unavailable_model_name:
            raise ArchitectureFailure("proposal_source_unavailable", "Source access revoked")

    async def load(
        self,
        expected_version: int | None = None,
        expected_digest: str | None = None,
        requirement_ref: EntityRevision | None = None,
        view_id: UUID | None = None,
    ) -> VerifiedProposalBase:
        assert expected_version == self.base.pins.version
        assert expected_digest == self.base.pins.digest
        assert requirement_ref == self.base.pins.requirement_refs[0]
        assert view_id == self.base.model.views[0].id
        return self.base


@dataclass
class AcceptanceCase:
    resources: PublicationResources
    record: ProposalRecord
    preflight: ControlledPreflight
    acceptance: ProposalAcceptance

    def command(self) -> ProposalCommand:
        return ProposalCommand(
            operation_id=uuid4(),
            expected_version=1,
            expected_review_digest=self.record.view.review_digest,
        )

    async def accept(self, command: ProposalCommand) -> ProposalView:
        return await self.acceptance.accept(self.record.view.proposal_id, command)

    async def assert_durable(self, version: int, status: str) -> None:
        session: AsyncSession
        async with self.resources.sessions() as session:
            assert (
                await session.scalar(select(func.count()).select_from(ArchitectureRevisionRow))
                == version
            )
        store: SqlAlchemyProposalStore
        async with proposal_stores(self.resources.sessions).open() as store:
            assert (await store.get(self.record.view.proposal_id)).view.status == status


async def _create_review_chat(resources: PublicationResources) -> UUID:
    chat_id: UUID = uuid4()
    session: AsyncSession
    async with resources.sessions.begin() as session:
        session.add(
            ChatRow(id=chat_id, task_id=resources.binding.task_id, title="Accept exact diff")
        )
    return chat_id


@asynccontextmanager
async def acceptance_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    data_flows: bool = False,
    interactions: bool = False,
    reserved_branch: str | None = None,
) -> AsyncGenerator[AcceptanceCase]:
    async with publication_resources(
        tmp_path, monkeypatch, reserved_branch=reserved_branch
    ) as resources:
        record: ProposalRecord
        base: VerifiedProposalBase
        record, base = acceptance_record(
            resources.scope.workspace_id,
            resources.binding.task_id,
            await _create_review_chat(resources),
            resources.binding.head_sha or "",
        )
        if data_flows:
            record, base, _, _ = data_record((record, base))
        if interactions:
            record, base, _, _ = interaction_record((record, base))
        await resources.save_model(base.model, 0)
        store: SqlAlchemyProposalStore
        async with proposal_stores(resources.sessions).open() as store:
            await store.claim(
                replace(
                    record,
                    state=ProposalState.from_view(running_record(record).view),
                ),
                "1" * 64,
            )
            assert await store.finish(record)
        resolver: TaskContextResolver = await resources.app.state.dishka_container.get(
            TaskContextResolver
        )
        task: ArchitectureTaskContext[ArchitectureProposalReader] = await resolver.resolve(
            resources.binding.task_id, TaskAccess.READ
        )
        publication: PublicationRuntime = await resources.app.state.dishka_container.get(
            PublicationRuntime
        )
        codec: ArchitectureCodec = await resources.app.state.dishka_container.get(ArchitectureCodec)
        preflight: ControlledPreflight = ControlledPreflight(task, codec, publication, base)
        yield AcceptanceCase(
            resources,
            record,
            preflight,
            ProposalAcceptance(
                proposal_stores(resources.sessions), preflight, task, codec, publication
            ),
        )
