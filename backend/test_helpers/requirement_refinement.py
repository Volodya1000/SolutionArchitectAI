from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from typing import Final
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI

from backend.test_helpers.discussion_resources import (
    Resources,
    content_chunks,
    seed_analysis,
    upload,
)
from backend.test_helpers.sql_store_setup import chat_store_setup
from solution_architect_ai.application.internal.agents.requirement_refinement_agent import (
    RequirementRefinementAgent,
)
from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementInput,
)
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumRefinementPin,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView, RunView, StartRun
from solution_architect_ai.application.models.inbound.discussion_models import (
    CreateDiscussion,
    RequirementSubject,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    AcceptRefinement,
    PrepareRefinement,
    RefinementContent,
    RefinementEvent,
)
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.requirement_refinement_service import (
    RequirementRefinementService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.storage.local_files_storage import LocalFileStorage
from solution_architect_ai.persistence.discussions.requirement_refinements import (
    SqlRequirementRefinementStore,
)
from solution_architect_ai.persistence.documents.brd_addendum_store import (
    SqlAlchemyBrdAddendumStore,
)
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

CONTENT: Final[RefinementContent] = RefinementContent(
    text="Publish reports only for the pilot; keep the original schedule.",
    reason="A limited pilot was requested.",
    scope="Pilot reports only",
    conditions="The original schedule remains applicable.",
    divergence="Publication is limited to the pilot.",
    open_remainder="The general rollout remains undecided.",
)


@dataclass(frozen=True)
class Case:
    resources: Resources
    service: RequirementRefinementService
    addendums: BrdAddendumService
    chat_id: UUID
    version: DocumentVersionView
    proposal: RefinementEvent

    def accept(self) -> AcceptRefinement:
        return AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=self.proposal.version,
            proposal_id=self.proposal.proposal_id,
        )

    async def save_command(self) -> SaveBrdAddendum:
        receipt: RefinementEvent = await self.service.execute(self.chat_id, self.accept())
        assert receipt.receipt is not None
        return SaveBrdAddendum(
            operation_id=uuid4(),
            decisions=[],
            text="Reviewed pilot addendum.  ",
            refinements=[AddendumRefinementPin(refinement_id=receipt.receipt.id, revision=1)],
        )


@asynccontextmanager
async def prepare_refinement_case(
    discussion_resources: Resources, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[Case]:
    resources: Resources = discussion_resources
    version: DocumentVersionView = await upload(resources)
    run_id: UUID
    requirement_id: UUID
    run_id, requirement_id = await seed_analysis(resources, version, None)
    chat: ChatView = await resources.discussions.create(
        CreateDiscussion(
            operation_id=uuid4(),
            subject=RequirementSubject(
                kind="requirement", run_id=run_id, requirement_id=requirement_id
            ),
        )
    )
    store: SqlAlchemyStore
    async with chat_store_setup(resources.stores.sessions).open() as store:
        run: RunView = await store.start(
            chat.id,
            StartRun(
                command_id=uuid4(),
                content="Limit publication to the pilot, preserving the original schedule.",
            ),
            "test",
            "test",
        )
        await store.set_status(run.id, RunStatus.RUNNING)
        await store.append(run.id, "Ready for review.")
        await store.set_status(run.id, RunStatus.COMPLETED)

    async def generate(
        _self: RequirementRefinementAgent, _context: RefinementInput
    ) -> RefinementContent:
        return CONTENT

    monkeypatch.setattr(RequirementRefinementAgent, "prepare", generate)
    app: FastAPI = create_app()
    async with app.state.dishka_container:
        agent: RequirementRefinementAgent = await app.state.dishka_container.get(
            RequirementRefinementAgent
        )
        service: RequirementRefinementService = RequirementRefinementService(
            SqlAlchemyStoreContext(
                resources.stores.sessions,
                partial(SqlRequirementRefinementStore, actor=resources.stores.actor),
            ),
            resources.stores.actor,
            agent,
            ClarificationService(resources.clarifications, resources.documents),
        )
        addendums: BrdAddendumService = BrdAddendumService(
            SqlAlchemyStoreContext(
                resources.stores.sessions,
                partial(SqlAlchemyBrdAddendumStore, actor=resources.stores.actor),
            ),
            resources.documents,
            LocalFileStorage(resources.directory),
            resources.stores.actor,
        )
        proposal: RefinementEvent = await service.execute(
            chat.id,
            PrepareRefinement(
                action="prepare",
                operation_id=uuid4(),
                expected_version=0,
                last_message_id=run.assistant_message_id,
            ),
        )
        yield Case(resources, service, addendums, chat.id, version, proposal)


async def prepare_related_requirement(
    case: Case, additional_sources: list[SourceRef]
) -> tuple[UUID, RefinementEvent]:
    run_id: UUID
    requirement_id: UUID
    run_id, requirement_id = await seed_analysis(
        case.resources, case.version, None, additional_sources=additional_sources
    )
    chat: ChatView = await case.resources.discussions.create(
        CreateDiscussion(
            operation_id=uuid4(),
            subject=RequirementSubject(
                kind="requirement", run_id=run_id, requirement_id=requirement_id
            ),
        )
    )
    store: SqlAlchemyStore
    async with chat_store_setup(case.resources.stores.sessions).open() as store:
        run: RunView = await store.start(
            chat.id,
            StartRun(command_id=uuid4(), content="Review the dependent pilot rule."),
            "test",
            "test",
        )
        await store.set_status(run.id, RunStatus.RUNNING)
        await store.append(run.id, "Ready for review.")
        await store.set_status(run.id, RunStatus.COMPLETED)
    proposal: RefinementEvent = await case.service.execute(
        chat.id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=0,
            last_message_id=run.assistant_message_id,
        ),
    )
    return chat.id, proposal


async def dependent_proposal(
    case: Case,
) -> tuple[DocumentVersionView, RefinementEvent, UUID, RefinementEvent]:
    secondary: DocumentVersionView = await upload(case.resources)
    source: SourceRef = await case.resources.discussions.source_reference(
        secondary.version_id,
        (await case.resources.documents.get_parsed_document(secondary.version_id))
        .fragments[0]
        .fragment_id,
    )
    chat_id: UUID
    proposal: RefinementEvent
    chat_id, proposal = await prepare_related_requirement(case, [source])
    accepted: RefinementEvent = await case.service.execute(
        chat_id,
        AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=proposal.proposal_id,
        ),
    )
    assert accepted.receipt is not None
    dependent_chat: UUID
    dependent: RefinementEvent
    dependent_chat, dependent = await prepare_related_requirement(case, [])
    assert [anchor.id for anchor in dependent.basis.related_refinements] == [accepted.receipt.id]
    assert {pin.version_id for pin in dependent.basis.related_refinements[0].source_versions} == {
        case.version.version_id,
        secondary.version_id,
    }
    return secondary, accepted, dependent_chat, dependent


async def change_secondary_source(resources: Resources, version: DocumentVersionView) -> None:
    updated: DocumentVersionView = await resources.documents.upload(
        UploadDocument(
            operation_id=uuid4(),
            filename=version.original_name,
            mime_type="text/markdown",
            file_id=version.file_id,
        ),
        content_chunks(b"# Reporting\n\nR03 Reports must be retained for 14 days.\n"),
    )
    assert updated.version_id != version.version_id
    assert updated.sha256 != version.sha256
