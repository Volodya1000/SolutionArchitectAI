import asyncio
import hashlib
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Final, Protocol
from uuid import UUID, uuid4, uuid5

import pytest
from alembic import command as migrations
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from backend.test_helpers.discussion_resources import (
    Resources,
    content_chunks,
    seed_analysis,
    upload,
)
from backend.test_helpers.sql_store_setup import chat_store_setup
from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
from solution_architect_ai.application.errors.chat_errors import Conflict, Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.internal.agents.requirement_refinement_agent import (
    RequirementRefinementAgent,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.discussion.discussion_context_builder import (
    DiscussionContextBuilder,
)
from solution_architect_ai.application.internal.models.discussion_input_models import (
    DiscussionInput,
)
from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementInput,
)
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumDecisionPin,
    AddendumRefinementPin,
    BrdAddendumView,
    PrepareBrdAddendum,
    PreparedBrdAddendum,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView, RunView, StartRun
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    SourceVersion,
)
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
    RefinementAction,
    RefinementBasis,
    RefinementContent,
    RefinementEvent,
    RefinementReview,
    RefineRequirement,
    RejectRefinement,
)
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.models.outbound.document_models import StagedFile
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.requirement_refinement_service import (
    RequirementRefinementService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.storage.local_files_storage import LocalFileStorage
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.discussions.requirement_refinements import (
    SqlRequirementRefinementStore,
)
from solution_architect_ai.persistence.documents.brd_addendum_store import (
    SqlAlchemyBrdAddendumStore,
)
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
CONTENT: Final[RefinementContent] = RefinementContent(
    text="Publish reports only for the pilot; keep the original schedule.",
    reason="A limited pilot was requested.",
    scope="Pilot reports only",
    conditions="The original schedule remains applicable.",
    divergence="Publication is limited to the pilot.",
    open_remainder="The general rollout remains undecided.",
)


class ReadBasis(Protocol):
    def __call__(
        self, store: SqlRequirementRefinementStore, chat_id: UUID, /, *, lock: bool = False
    ) -> Awaitable[RefinementBasis]: ...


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


@pytest.fixture(name="case")
async def refinement_case(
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


async def test_two_confirmations_keep_source_and_cancelled_draft(case: Case) -> None:
    original: bytes = await case.resources.documents.read(case.version.version_id)
    state: ClarificationView = await case.service.clarifications.get(
        case.proposal.basis.analysis.run_id
    )
    accepted: RefinementEvent = await case.service.execute(case.chat_id, case.accept())
    assert accepted.receipt is not None
    assert accepted.receipt.content == CONTENT
    assert accepted.receipt.author_id == case.resources.stores.actor.id
    assert await case.service.list_current(state.run_id) == [accepted.receipt]
    assert await case.addendums.list_addendums(case.version.version_id) == []
    draft: PreparedBrdAddendum = await case.addendums.prepare(
        case.version.version_id,
        PrepareBrdAddendum(
            decisions=[],
            refinements=[AddendumRefinementPin(refinement_id=accepted.receipt.id, revision=1)],
        ),
    )
    assert draft.refinements[0].refinement == accepted.receipt
    assert CONTENT.text in draft.text
    assert await case.resources.documents.read(case.version.version_id) == original
    assert await case.service.clarifications.get(state.run_id) == state
    assert (await case.service.get(case.chat_id)).events[-1].receipt == accepted.receipt
    assert await case.addendums.list_addendums(case.version.version_id) == []


async def test_rejection_does_not_create_effective_revision(case: Case) -> None:
    rejected: RefinementEvent = await case.service.execute(
        case.chat_id,
        RejectRefinement(
            action="reject",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=case.proposal.proposal_id,
            reason="Scope needs more work.",
        ),
    )
    assert rejected.status == "rejected"
    assert rejected.reason == "Scope needs more work."
    assert rejected.receipt is None
    assert (
        await case.service.latest(
            case.proposal.basis.analysis.run_id, case.proposal.basis.requirement_id
        )
        is None
    )
    assert await case.addendums.list_addendums(case.version.version_id) == []


async def test_accept_race_replay_and_changed_payload(case: Case) -> None:
    command: AcceptRefinement = case.accept()
    results: list[RefinementEvent] = list(
        await asyncio.gather(*(case.service.execute(case.chat_id, command) for _ in range(3)))
    )
    assert results == [results[0]] * 3
    assert len((await case.service.get(case.chat_id)).events) == 2
    await upload(case.resources, case.version.file_id)
    assert await case.service.execute(case.chat_id, command) == results[0]
    with pytest.raises(Conflict, match="operation_payload_changed"):
        await case.service.execute(
            case.chat_id,
            RejectRefinement(
                action="reject",
                operation_id=command.operation_id,
                expected_version=1,
                proposal_id=command.proposal_id,
                reason="Changed command",
            ),
        )


async def test_second_tab_cannot_accept_superseded_proposal(case: Case) -> None:
    await case.service.execute(
        case.chat_id,
        RefineRequirement(
            action="refine",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=case.proposal.proposal_id,
            content=RefinementContent(**{**CONTENT.model_dump(), "scope": "A narrower pilot"}),
        ),
    )
    with pytest.raises(Conflict, match="refinement_review_changed"):
        await case.service.execute(case.chat_id, case.accept())
    assert (
        await case.service.latest(
            case.proposal.basis.analysis.run_id, case.proposal.basis.requirement_id
        )
        is None
    )


async def test_source_change_requires_review(case: Case) -> None:
    await upload(case.resources, case.version.file_id)
    assert not (await case.service.get(case.chat_id)).current
    with pytest.raises(Conflict, match="refinement_basis_changed"):
        await case.service.execute(case.chat_id, case.accept())


async def test_published_file_sql_failure_recovers_exact_intent(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    command: SaveBrdAddendum = await case.save_command()
    install: Callable[[SqlAlchemyBrdAddendumStore, UUID], Awaitable[None]] = (
        SqlAlchemyBrdAddendumStore.install
    )

    async def fail(_self: SqlAlchemyBrdAddendumStore, _operation_id: UUID) -> None:
        raise RuntimeError("SQL rollback after file publication")

    monkeypatch.setattr(SqlAlchemyBrdAddendumStore, "install", fail)
    with pytest.raises(RuntimeError, match="SQL rollback"):
        await case.addendums.save(case.version.version_id, command)
    assert (
        len(list((case.resources.directory / str(case.resources.stores.actor.task_id)).iterdir()))
        == 2
    )
    assert await case.addendums.list_addendums(case.version.version_id) == []
    monkeypatch.setattr(SqlAlchemyBrdAddendumStore, "install", install)
    reopened: BrdAddendumService = BrdAddendumService(
        case.addendums.store_context,
        case.resources.documents,
        LocalFileStorage(case.resources.directory),
        case.resources.stores.actor,
    )
    saved: BrdAddendumView = await reopened.save(case.version.version_id, command)
    assert saved.text == command.text
    assert await case.addendums.save(case.version.version_id, command) == saved
    assert await case.addendums.list_addendums(case.version.version_id) == [saved]
    assert (
        len(list((case.resources.directory / str(case.resources.stores.actor.task_id)).iterdir()))
        == 2
    )


async def test_addendum_retry_after_lost_response_and_new_source(case: Case) -> None:
    command: SaveBrdAddendum = await case.save_command()
    saved: BrdAddendumView = await case.addendums.save(case.version.version_id, command)
    await upload(case.resources, case.version.file_id)
    assert await case.addendums.save(case.version.version_id, command) == saved
    assert await case.addendums.list_addendums(case.version.version_id) == [saved]
    with pytest.raises(BrdAddendumConflict):
        await case.addendums.save(
            case.version.version_id,
            SaveBrdAddendum(**{**command.model_dump(), "operation_id": uuid4()}),
        )


async def test_two_addendum_versions_keep_original_basis_snapshots(case: Case) -> None:
    first: SaveBrdAddendum = await case.save_command()
    saved: BrdAddendumView = await case.addendums.save(case.version.version_id, first)
    next_proposal: RefinementEvent = await case.service.execute(
        case.chat_id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=2,
            last_message_id=case.proposal.message_ids[-1],
        ),
    )
    revised: RefinementEvent = await case.service.execute(
        case.chat_id,
        RefineRequirement(
            action="refine",
            operation_id=uuid4(),
            expected_version=3,
            proposal_id=next_proposal.proposal_id,
            content=RefinementContent(
                **{**CONTENT.model_dump(), "text": "A second independent reviewed wording"}
            ),
        ),
    )
    accepted: RefinementEvent = await case.service.execute(
        case.chat_id,
        AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=4,
            proposal_id=revised.proposal_id,
        ),
    )
    assert accepted.receipt is not None
    assert accepted.receipt.revision == 2
    assert accepted.receipt.basis.previous_id == saved.refinements[0].refinement.id
    second: BrdAddendumView = await case.addendums.save(
        case.version.version_id,
        SaveBrdAddendum(
            operation_id=uuid4(),
            decisions=[],
            text="Second exact reviewed file",
            refinements=[AddendumRefinementPin(refinement_id=accepted.receipt.id, revision=2)],
        ),
    )
    assert await case.addendums.list_addendums(case.version.version_id) == [saved, second]
    assert saved.refinements[0].refinement.content == CONTENT
    assert second.refinements[0].refinement.content.text == "A second independent reviewed wording"


async def test_refinement_receipt_failure_rolls_back_approval(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    append: Callable[
        [SqlRequirementRefinementStore, UUID, RefinementAction, RefinementEvent], Awaitable[None]
    ] = SqlRequirementRefinementStore.append

    async def fail(
        store: SqlRequirementRefinementStore,
        chat_id: UUID,
        command: RefinementAction,
        event: RefinementEvent,
    ) -> None:
        await append(store, chat_id, command, event)
        raise RuntimeError("Receipt transaction failed")

    monkeypatch.setattr(SqlRequirementRefinementStore, "append", fail)
    with pytest.raises(RuntimeError, match="Receipt transaction failed"):
        await case.service.execute(case.chat_id, case.accept())
    assert (await case.service.get(case.chat_id)).events == [case.proposal]
    assert (
        await case.service.latest(
            case.proposal.basis.analysis.run_id, case.proposal.basis.requirement_id
        )
        is None
    )


async def test_saved_addendum_is_not_reconstructed_when_file_is_missing(case: Case) -> None:
    command: SaveBrdAddendum = await case.save_command()
    saved: BrdAddendumView = await case.addendums.save(case.version.version_id, command)
    storage: LocalFileStorage = LocalFileStorage(case.resources.directory)
    storage.path(saved.storage_key).unlink()
    with pytest.raises(DocumentFailure):
        await case.addendums.save(case.version.version_id, command)
    assert not storage.path(saved.storage_key).exists()
    assert (await case.service.get(case.chat_id)).events[-1].receipt is not None


async def test_addendum_pending_intent_cannot_adopt_new_requirement_basis(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    command: SaveBrdAddendum = await case.save_command()
    install: Callable[[SqlAlchemyBrdAddendumStore, UUID], Awaitable[None]] = (
        SqlAlchemyBrdAddendumStore.install
    )

    async def fail(_self: SqlAlchemyBrdAddendumStore, _operation_id: UUID) -> None:
        raise RuntimeError("Finalization failed")

    monkeypatch.setattr(SqlAlchemyBrdAddendumStore, "install", fail)
    with pytest.raises(RuntimeError, match="Finalization failed"):
        await case.addendums.save(case.version.version_id, command)
    monkeypatch.setattr(SqlAlchemyBrdAddendumStore, "install", install)
    next_proposal: RefinementEvent = await case.service.execute(
        case.chat_id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=2,
            last_message_id=case.proposal.message_ids[-1],
        ),
    )
    await case.service.execute(
        case.chat_id,
        AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=3,
            proposal_id=next_proposal.proposal_id,
        ),
    )
    with pytest.raises(BrdAddendumConflict, match="addendum_refinement_changed"):
        await case.addendums.save(case.version.version_id, command)
    assert await case.addendums.list_addendums(case.version.version_id) == []


async def test_reader_cannot_approve_or_adopt_another_authors_receipt(case: Case) -> None:
    actor: ActorContext = replace(case.resources.stores.actor, can_write=False)
    reader: RequirementRefinementService = RequirementRefinementService(
        SqlAlchemyStoreContext(
            case.resources.stores.sessions, partial(SqlRequirementRefinementStore, actor=actor)
        ),
        actor,
        case.service.agent,
        case.service.clarifications,
    )
    with pytest.raises(PermissionDenied):
        await reader.execute(case.chat_id, case.accept())
    command: AcceptRefinement = case.accept()
    await case.service.execute(case.chat_id, command)
    other: ActorContext = replace(case.resources.stores.actor, id=uuid4())
    outsider: RequirementRefinementService = RequirementRefinementService(
        SqlAlchemyStoreContext(
            case.resources.stores.sessions, partial(SqlRequirementRefinementStore, actor=other)
        ),
        other,
        case.service.agent,
        case.service.clarifications,
    )
    with pytest.raises(Missing):
        await outsider.execute(case.chat_id, command)


async def test_migration_preserves_populated_legacy_addendum_and_source(case: Case) -> None:
    legacy_run: UUID
    _requirement: UUID
    legacy_run, _requirement = await seed_analysis(case.resources, case.version, "Every morning")
    state: ClarificationView = await case.service.clarifications.get(legacy_run)
    saved: BrdAddendumView = await case.addendums.save(
        case.version.version_id,
        SaveBrdAddendum(
            operation_id=uuid4(),
            decisions=[AddendumDecisionPin(decision_id=state.decisions[0].decision_id, revision=1)],
            text="Legacy reviewed decision supplement",
        ),
    )
    original: bytes = await case.resources.documents.read(case.version.version_id)

    def roundtrip(connection: Connection) -> None:
        config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
        config.attributes["connection"] = connection
        migrations.downgrade(config, "0030_answer_reviews")
        before: str = str(
            connection.execute(
                text("SELECT snapshot_json FROM brd_addendums WHERE id = :id"), {"id": saved.id}
            ).scalar_one()
        )
        migrations.upgrade(config, "head")
        after: str = str(
            connection.execute(
                text("SELECT snapshot_json FROM brd_addendums WHERE id = :id"), {"id": saved.id}
            ).scalar_one()
        )
        assert after == before
        assert (
            connection.execute(
                text("SELECT installed FROM brd_addendums WHERE id = :id"), {"id": saved.id}
            ).scalar_one()
            is True
        )

    session: AsyncSession
    async with case.resources.stores.sessions() as session, session.begin():
        connection: AsyncConnection = await session.connection()
        await connection.run_sync(roundtrip)
    assert await case.addendums.list_addendums(case.version.version_id) == [saved]
    assert await case.resources.documents.read(case.version.version_id) == original
    assert await case.service.clarifications.get(legacy_run) == state


async def test_related_approved_wording_is_pinned_and_changes_stale_proposal(case: Case) -> None:
    accepted: RefinementEvent = await case.service.execute(case.chat_id, case.accept())
    assert accepted.receipt is not None
    run_id: UUID
    requirement_id: UUID
    run_id, requirement_id = await seed_analysis(case.resources, case.version, None)
    other: ChatView = await case.resources.discussions.create(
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
            other.id,
            StartRun(command_id=uuid4(), content="Discuss a related rule separately."),
            "test",
            "test",
        )
        await store.set_status(run.id, RunStatus.RUNNING)
        await store.append(run.id, "Ready for independent review.")
        await store.set_status(run.id, RunStatus.COMPLETED)
    proposal: RefinementEvent = await case.service.execute(
        other.id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=0,
            last_message_id=run.assistant_message_id,
        ),
    )
    assert len(proposal.basis.related_refinements) == 1
    assert proposal.basis.related_refinements[0].id == accepted.receipt.id
    assert proposal.basis.related_refinements[0].content == CONTENT
    assert proposal.basis.related_refinements[0].source_versions == case.proposal.basis.sources
    builder: DiscussionContextBuilder = DiscussionContextBuilder(
        case.resources.discussions,
        case.resources.stores,
        case.service.clarifications,
        None,
        case.service.refinements,
    )
    prepared: PreparedDiscussion | None = await builder.prepare(other.id)
    assert prepared is not None
    payload: DiscussionInput = DiscussionInput.model_validate_json(prepared.messages[1].content)
    assert payload.approved_refinements[0].id == accepted.receipt.id
    assert payload.approved_refinements[0].content == CONTENT
    assert payload.analysis is not None
    assert payload.analysis.requirements[0].original_text == "R03 Reports must be published."

    changed: RefinementEvent = await case.service.execute(
        case.chat_id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=2,
            last_message_id=case.proposal.message_ids[-1],
        ),
    )
    await case.service.execute(
        case.chat_id,
        AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=3,
            proposal_id=changed.proposal_id,
        ),
    )
    assert not (await case.service.get(other.id)).current
    with pytest.raises(Conflict, match="refinement_basis_changed"):
        await case.service.execute(
            other.id,
            AcceptRefinement(
                action="accept",
                operation_id=uuid4(),
                expected_version=1,
                proposal_id=proposal.proposal_id,
            ),
        )


async def test_foreign_task_cannot_read_or_accept_original_requirement(case: Case) -> None:
    other_task: UUID = uuid4()
    session: AsyncSession
    async with case.resources.stores.sessions() as session, session.begin():
        original: TaskRow | None = await session.get(TaskRow, case.resources.stores.actor.task_id)
        assert original is not None
        session.add(
            TaskRow(
                id=other_task,
                project_id=original.project_id,
                repository_id=original.repository_id,
                branch_ref=f"refs/heads/task/{other_task}",
                title="Other task",
            )
        )
    actor: ActorContext = replace(case.resources.stores.actor, task_id=other_task)
    foreign: RequirementRefinementService = RequirementRefinementService(
        SqlAlchemyStoreContext(
            case.resources.stores.sessions, partial(SqlRequirementRefinementStore, actor=actor)
        ),
        actor,
        case.service.agent,
        case.service.clarifications,
    )
    with pytest.raises(Missing):
        await foreign.get(case.chat_id)
    with pytest.raises(Missing):
        await foreign.list_current(case.proposal.basis.analysis.run_id)
    with pytest.raises(Missing):
        await foreign.execute(case.chat_id, case.accept())
    assert (await case.service.get(case.chat_id)).events == [case.proposal]


async def test_manual_answer_transaction_invalidates_prepared_requirement_review(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id: UUID = case.proposal.basis.analysis.run_id
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="manual-scope",
        text="Which scope is approved?",
        basis="Scope undecided",
        dependent_decision="Rollout",
        blocking=True,
        requirement_ids=[case.proposal.basis.requirement_id],
        sources=case.proposal.basis.sources,
    )
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        await store.save_questions(run_id, [question])
    proposal: RefinementEvent = await case.service.execute(
        case.chat_id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=1,
            last_message_id=case.proposal.message_ids[-1],
        ),
    )
    manual_written: asyncio.Event = asyncio.Event()
    review_locking: asyncio.Event = asyncio.Event()
    release_manual: asyncio.Event = asyncio.Event()
    basis: ReadBasis = SqlRequirementRefinementStore.basis

    async def observed_basis(
        self: SqlRequirementRefinementStore, chat_id: UUID, *, lock: bool = False
    ) -> RefinementBasis:
        if lock:
            review_locking.set()
        return await basis(self, chat_id, lock=lock)

    async def manual_answer() -> DecisionResult:
        store: SqlAlchemyClarificationStore
        command: AnswerClarification = AnswerClarification(
            operation_id=uuid4(),
            expected_question_revision=1,
            kind="answer",
            text="A separately reviewed manual answer",
            basis="Manual form",
            source_versions=[
                SourceVersion(version_id=case.version.version_id, sha256=case.version.sha256)
            ],
        )
        async with case.resources.clarifications.open() as store:
            await store.preflight_answer(run_id, question.id, command)
            receipt: DecisionResult = await store.answer(run_id, question.id, command)
            manual_written.set()
            await release_manual.wait()
            return receipt

    async def accept_old_proposal() -> None:
        with pytest.raises(Conflict, match="refinement_basis_changed"):
            await case.service.execute(
                case.chat_id,
                AcceptRefinement(
                    action="accept",
                    operation_id=uuid4(),
                    expected_version=2,
                    proposal_id=proposal.proposal_id,
                ),
            )

    monkeypatch.setattr(SqlRequirementRefinementStore, "basis", observed_basis)
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        manual: asyncio.Task[DecisionResult] = group.create_task(manual_answer())
        await manual_written.wait()
        group.create_task(accept_old_proposal())
        await review_locking.wait()
        release_manual.set()
    assert (await case.service.clarifications.get(run_id)).decisions == [manual.result()]
    assert await case.service.latest(run_id, case.proposal.basis.requirement_id) is None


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


async def test_related_refinement_requires_every_source_before_acceptance(case: Case) -> None:
    secondary: DocumentVersionView
    accepted: RefinementEvent
    chat_id: UUID
    proposal: RefinementEvent
    secondary, accepted, chat_id, proposal = await dependent_proposal(case)
    await change_secondary_source(case.resources, secondary)
    with pytest.raises(Conflict, match="refinement_basis_changed"):
        await case.service.execute(
            chat_id,
            AcceptRefinement(
                action="accept",
                operation_id=uuid4(),
                expected_version=1,
                proposal_id=proposal.proposal_id,
            ),
        )
    state: RefinementReview = await case.service.get(chat_id)
    assert not state.current
    assert state.basis.related_refinements == []
    assert state.events == [proposal]
    assert accepted.receipt is not None
    assert (await case.service.get(accepted.receipt.chat_id)).history[-1] == accepted


async def test_related_source_change_between_publication_and_finalization_preserves_history(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    secondary: DocumentVersionView
    source_accepted: RefinementEvent
    chat_id: UUID
    proposal: RefinementEvent
    secondary, source_accepted, chat_id, proposal = await dependent_proposal(case)
    historical_source: bytes = await case.resources.documents.read(secondary.version_id)
    accept: AcceptRefinement = AcceptRefinement(
        action="accept", operation_id=uuid4(), expected_version=1, proposal_id=proposal.proposal_id
    )
    accepted: RefinementEvent = await case.service.execute(chat_id, accept)
    assert accepted.receipt is not None
    completed: SaveBrdAddendum = SaveBrdAddendum(
        operation_id=uuid4(),
        decisions=[],
        text="Completed dependent addendum.  ",
        refinements=[AddendumRefinementPin(refinement_id=accepted.receipt.id, revision=1)],
    )
    saved: BrdAddendumView = await case.addendums.save(case.version.version_id, completed)
    pending: SaveBrdAddendum = SaveBrdAddendum(
        **{**completed.model_dump(), "operation_id": uuid4(), "text": "Pending dependent addendum"}
    )
    target: str = (
        f"{case.resources.stores.actor.task_id}/"
        f"{uuid5(case.resources.stores.actor.task_id, f'brd-addendum/operation/{pending.operation_id}')}"
    )
    publish: Callable[[LocalFileStorage, StagedFile, str], Awaitable[None]] = (
        LocalFileStorage.publish
    )

    async def publish_then_change(storage: LocalFileStorage, staged: StagedFile, key: str) -> None:
        await publish(storage, staged, key)
        if key == target:
            await change_secondary_source(case.resources, secondary)

    monkeypatch.setattr(LocalFileStorage, "publish", publish_then_change)
    with pytest.raises(BrdAddendumConflict, match="addendum_refinement_changed"):
        await case.addendums.save(case.version.version_id, pending)
    monkeypatch.setattr(LocalFileStorage, "publish", publish)
    assert await case.addendums.candidates(case.version.version_id) == []
    assert await case.addendums.list_addendums(case.version.version_id) == [saved]
    assert await case.addendums.save(case.version.version_id, completed) == saved
    assert await case.service.execute(chat_id, accept) == accepted
    assert await case.resources.documents.read(secondary.version_id) == historical_source
    assert (await case.service.get(chat_id)).events == [proposal, accepted]
    assert (
        saved.refinements[0].refinement.basis.related_refinements
        == proposal.basis.related_refinements
    )
    assert source_accepted.receipt is not None
    assert (await case.service.get(source_accepted.receipt.chat_id)).history[-1] == source_accepted
    with pytest.raises(BrdAddendumConflict, match="addendum_refinement_changed"):
        await case.addendums.save(case.version.version_id, pending)
    assert (
        await LocalFileStorage(case.resources.directory).read(
            target, len(pending.text.encode()), hashlib.sha256(pending.text.encode()).hexdigest()
        )
        == pending.text.encode()
    )
