import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Final, Protocol
from uuid import UUID, uuid4

import pytest
from alembic import command as migrations
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.discussion_resources import Resources, seed_analysis, upload
from backend.test_helpers.sql_store_setup import chat_store_setup
from backend.test_helpers.transaction_barrier import TransactionBarrier
from solution_architect_ai.application.errors.chat_errors import Conflict, Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.agents.answer_agent import AnswerAgent
from solution_architect_ai.application.internal.agents.assumption_agent import AssumptionAgent
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerAction,
    AnswerContent,
    AnswerEvent,
    AnswerProposal,
    AppliedAnswer,
    ApplyAnswer,
    PrepareAnswer,
    RefineAnswer,
    RejectAnswer,
    RejectedAnswer,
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
    DiscussionView,
    QuestionSubject,
    RequirementSubject,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationOperationRow,
    ClarificationRunRow,
    QuestionLinkRow,
    QuestionRevisionRow,
    QuestionRow,
)
from solution_architect_ai.persistence.clarifications.clarification_queries import (
    ClarificationQueries,
)
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.discussions.answer_reviews import SqlAnswerReviewStore
from solution_architect_ai.persistence.discussions.models import AnswerReviewRow
from solution_architect_ai.persistence.documents.document_models import DocumentUploadRow
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass(frozen=True)
class Case:
    resources: Resources
    review: AnswerReviewService
    chat_id: UUID
    subject: QuestionSubject
    version: DocumentVersionView
    proposal: AnswerProposal

    def apply(self) -> ApplyAnswer:
        return ApplyAnswer(
            action="apply",
            operation_id=uuid4(),
            proposal_id=self.proposal.proposal_id,
            expected_version=1,
        )

    def reject(self) -> RejectAnswer:
        return RejectAnswer(
            action="reject",
            operation_id=uuid4(),
            proposal_id=self.proposal.proposal_id,
            expected_version=1,
            reason="Нужна проверка",
        )

    def refine(self) -> RefineAnswer:
        return RefineAnswer(
            action="refine",
            operation_id=uuid4(),
            proposal_id=self.proposal.proposal_id,
            expected_version=1,
            answer=AnswerContent(text="Только при локальном развёртывании", basis="Правка"),
        )

    async def execute(self, command: AnswerAction) -> AnswerEvent:
        return await self.review.execute(self.chat_id, command)

    async def state(self) -> ClarificationView:
        return await self.review.clarifications.get(self.subject.run_id)


def service(resources: Resources, actor: ActorContext, agent: AnswerAgent) -> AnswerReviewService:
    return AnswerReviewService(
        SqlAlchemyStoreContext(
            resources.stores.sessions, partial(SqlAnswerReviewStore, actor=actor)
        ),
        ClarificationService(resources.clarifications, resources.documents),
        actor,
        agent,
        AssumptionAgent(agent.generation),
    )


async def conversation(resources: Resources, chat_id: UUID, *, finish: bool = True) -> UUID:
    chat: SqlAlchemyStore
    async with chat_store_setup(resources.stores.sessions).open() as chat:
        run: RunView = await chat.start(
            chat_id,
            StartRun(command_id=uuid4(), content="Раз в сутки, только в будни."),
            "fake-chat",
            "test",
        )
        await chat.set_status(run.id, RunStatus.RUNNING)
        await chat.append(run.id, "Это расписание.")
        if finish:
            await chat.set_status(run.id, RunStatus.COMPLETED)
        return run.assistant_message_id


async def open_subject(resources: Resources, version: DocumentVersionView) -> QuestionSubject:
    run_id: UUID
    req: UUID
    run_id, req = await seed_analysis(resources, version, None)
    store: SqlAlchemyClarificationStore
    async with resources.clarifications.open() as store:
        state: ClarificationView = await store.get(run_id)
        question: ClarificationQuestion = ClarificationQuestion(
            id=uuid4(),
            gap_key="frequency",
            text="Как часто?",
            basis="Не задано",
            dependent_decision="Расписание",
            blocking=True,
            requirement_ids=[req],
            sources=state.requirements[0].sources,
            mandatory_conflict="Срок требует проверки",
        )
        await store.save_questions(run_id, [question])
    return QuestionSubject(kind="question", run_id=run_id, question_id=question.id, revision=1)


@pytest.fixture(name="case")
async def answer_case(
    discussion_resources: Resources, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[Case]:
    resources: Resources = discussion_resources
    version: DocumentVersionView = await upload(resources)
    subject: QuestionSubject = await open_subject(resources, version)
    chat: ChatView = await resources.discussions.create(
        CreateDiscussion(operation_id=uuid4(), subject=subject)
    )
    last: UUID = await conversation(resources, chat.id)
    monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "32768")
    app: FastAPI = create_app()
    async with app.state.dishka_container:
        agent: AnswerAgent = await app.state.dishka_container.get(AnswerAgent)
        review: AnswerReviewService = service(resources, resources.stores.actor, agent)
        proposal: AnswerEvent = await review.execute(
            chat.id,
            PrepareAnswer(
                action="prepare", operation_id=uuid4(), expected_version=0, last_message_id=last
            ),
        )
        assert isinstance(proposal, AnswerProposal)
        assert proposal.answer.text == "Раз в сутки, только в будни."
        yield Case(resources, review, chat.id, subject, version, proposal)


async def test_apply_and_lost_response_replay_after_source_changes(case: Case) -> None:
    command: ApplyAnswer = case.apply()
    actor: ActorContext = replace(case.resources.stores.actor, id=uuid4(), name="Применивший")
    reviewer: AnswerReviewService = service(case.resources, actor, case.review.agent)
    a: AnswerEvent
    b: AnswerEvent
    a, b = await asyncio.gather(
        reviewer.execute(case.chat_id, command), reviewer.execute(case.chat_id, command)
    )
    assert a == b
    assert isinstance(a, AppliedAnswer)
    state: ClarificationView = await case.state()
    assert state.decisions == [a.receipt]
    assert a.receipt.author_id == actor.id
    assert a.receipt.author == actor.name
    assert a.receipt.text == case.proposal.answer.text
    assert a.receipt.kind == "answer"
    assert a.receipt.question_id == case.subject.question_id
    assert a.receipt.source_versions == (
        SourceVersion(version_id=case.version.version_id, sha256=case.version.sha256),
    )
    assert state.resume_version == 1
    assert state.resume_pending
    assert state.questions[0].blocks_completion
    await upload(case.resources, case.version.file_id)
    reopened: AnswerReviewService = service(case.resources, actor, case.review.agent)
    assert await reopened.execute(case.chat_id, command) == a
    assert (await reopened.get(case.chat_id)).events == (case.proposal, a)
    changed: ApplyAnswer = case.apply()
    changed.operation_id = command.operation_id
    changed.proposal_id = uuid4()
    with pytest.raises(Conflict, match="operation_payload_changed"):
        await reopened.execute(case.chat_id, changed)
    with pytest.raises(Conflict, match="answer_review_changed"):
        await reopened.execute(case.chat_id, case.apply())
    assert (await case.state()).resume_version == 1


async def test_reject_keeps_question_and_conflict_open(case: Case) -> None:
    rejection: AnswerEvent = await case.execute(case.reject())
    assert isinstance(rejection, RejectedAnswer)
    assert rejection.reason == "Нужна проверка"
    assert (await case.review.get(case.chat_id)).events == (case.proposal, rejection)
    state: ClarificationView = await case.state()
    assert state.questions[0].status == "open"
    assert state.questions[0].blocks_completion
    assert state.decisions == []
    assert state.resume_version == 0


async def test_replacement_requires_its_own_confirmation(case: Case) -> None:
    edit: RefineAnswer = case.refine()
    revision: AnswerEvent = await case.execute(edit)
    assert isinstance(revision, AnswerProposal)
    assert revision.previous_id == case.proposal.proposal_id
    with pytest.raises(Conflict, match="answer_review_changed"):
        await case.execute(case.apply())
    assert (await case.state()).decisions == []
    result: AnswerEvent = await case.execute(
        ApplyAnswer(
            action="apply",
            operation_id=uuid4(),
            proposal_id=revision.proposal_id,
            expected_version=2,
        )
    )
    assert isinstance(result, AppliedAnswer)
    assert result.receipt.text == edit.answer.text


@pytest.mark.parametrize("race", ["reject", "refine", "apply"])
async def test_one_transition_wins(case: Case, race: str) -> None:
    choices: dict[str, AnswerAction] = {
        "reject": case.reject(),
        "refine": case.refine(),
        "apply": case.apply(),
    }
    peer: AnswerAction = choices[race]
    outcomes: Sequence[AnswerEvent | BaseException] = await asyncio.gather(
        case.execute(case.apply()), case.execute(peer), return_exceptions=True
    )
    events: tuple[AnswerEvent, ...] = (await case.review.get(case.chat_id)).events
    assert len(events) == 2
    assert events[1] in outcomes
    assert sum(isinstance(o, Conflict) for o in outcomes) == 1
    state: ClarificationView = await case.state()
    assert state.decisions == ([events[1].receipt] if isinstance(events[1], AppliedAnswer) else [])
    assert state.resume_version == len(state.decisions)


async def test_form_and_chat_compete_for_same_revision(case: Case) -> None:
    manual: AnswerClarification = AnswerClarification(
        operation_id=uuid4(),
        kind="answer",
        text="Из формы",
        basis="Другое основание",
        expected_question_revision=1,
        source_versions=[
            SourceVersion(version_id=case.version.version_id, sha256=case.version.sha256)
        ],
    )
    outcomes: Sequence[AnswerEvent | DecisionResult | BaseException] = await asyncio.gather(
        case.execute(case.apply()),
        case.review.clarifications.answer(case.subject.run_id, case.subject.question_id, manual),
        return_exceptions=True,
    )
    assert sum(isinstance(o, Conflict) for o in outcomes) == 1
    state: ClarificationView = await case.state()
    assert len(state.decisions) == state.resume_version == 1
    assert state.decisions[0].text == (
        manual.text if isinstance(outcomes[1], DecisionResult) else case.proposal.answer.text
    )


async def test_history_revision_supersedes_old_analysis(case: Case) -> None:
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        identity: QuestionRow | None = await store.session.get(
            QuestionRow, case.subject.question_id, with_for_update=True
        )
        assert identity is not None
        question: ClarificationQuestion = await store.bound_question(
            case.subject.run_id, case.subject.question_id
        )
        question.previous_basis = question.basis
        question.requirement_basis_fingerprints = {question.requirement_ids[0]: "changed"}
        await store.revise_question(identity, question)
        assert identity.revision == 2
    assert (await case.state()).questions[0].revision == 1
    with pytest.raises(Conflict, match="stale_question_revision"):
        await case.execute(case.apply())
    assert (await case.state()).decisions == []


async def test_source_upgrade_preserves_pinned_context_but_prevents_application(case: Case) -> None:
    await upload(case.resources, case.version.file_id)
    pinned: ClarificationView | None = await case.resources.discussions.get_clarifications(
        case.chat_id
    )
    assert pinned is not None
    assert pinned.history_id == case.subject.run_id
    assert pinned.requirements[0].id == pinned.questions[0].requirement_ids[0]
    assert pinned.requirements[0].sources[0].version_id == case.version.version_id
    assert not (await case.review.get(case.chat_id)).current_basis
    with pytest.raises(Conflict, match="stale_question_revision"):
        await case.execute(case.apply())


async def test_partial_generation_invalidates_old_review(case: Case) -> None:
    last: UUID = await conversation(case.resources, case.chat_id, finish=False)
    assert (await case.review.get(case.chat_id)).last_message_id is None
    with pytest.raises(Conflict, match="discussion_changed"):
        await case.execute(
            PrepareAnswer(
                action="prepare", operation_id=uuid4(), expected_version=1, last_message_id=last
            )
        )
    with pytest.raises(Conflict, match="discussion_changed"):
        await case.execute(case.apply())


async def test_sql_failure_rolls_back_both_records(case: Case) -> None:
    session: AsyncSession
    async with case.resources.stores.sessions.begin() as session:
        await session.execute(text("ALTER TABLE answer_reviews ADD CHECK (version < 2)"))
    with pytest.raises(IntegrityError):
        await case.execute(case.apply())
    state: ClarificationView = await case.state()
    assert state.questions[0].status == "open"
    assert state.decisions == []
    assert state.resume_version == 0
    assert (await case.review.get(case.chat_id)).events == (case.proposal,)


async def test_operation_access_rechecked(case: Case) -> None:
    command: ApplyAnswer = case.apply()
    await case.execute(command)
    actor: ActorContext = case.resources.stores.actor
    other: ActorContext
    for other in (replace(actor, task_id=uuid4()), replace(actor, workspace_id=uuid4())):
        foreign: AnswerReviewService = service(case.resources, other, case.review.agent)
        with pytest.raises(Missing):
            await foreign.get(case.chat_id)
        with pytest.raises(Missing):
            await foreign.execute(case.chat_id, command)
    reader: AnswerReviewService = service(
        case.resources, replace(actor, can_write=False), case.review.agent
    )
    with pytest.raises(PermissionDenied):
        await reader.execute(case.chat_id, command)


def upgrade(connection: Connection, *, old: bool) -> None:
    config: Config = Config("backend/alembic.ini")
    config.set_main_option("path_separator", "os")
    config.attributes["connection"] = connection
    if old:
        migrations.downgrade(config, "0029_architecture_checks")
    else:
        migrations.upgrade(config, "head")


async def test_upgrade_preserves_discussion_and_decision(discussion_resources: Resources) -> None:
    resources: Resources = discussion_resources
    # Only use today's document and chat stores against today's schema. The
    # downgrade leaves the source, decisions and discussion rows in place.
    version: DocumentVersionView = await upload(resources)
    run_id: UUID
    requirement_id: UUID
    run_id, requirement_id = await seed_analysis(resources, version, "Ежедневно")
    chat: ChatView = await resources.discussions.create(
        CreateDiscussion(
            operation_id=uuid4(),
            subject=RequirementSubject(
                kind="requirement", run_id=run_id, requirement_id=requirement_id
            ),
        )
    )
    before: DiscussionView | None = await resources.discussions.get(chat.id)
    assert before is not None
    session: AsyncSession
    async with resources.stores.sessions.begin() as session:
        await (await session.connection()).run_sync(upgrade, old=True)
        assert (
            await session.scalar(text("SELECT version_num FROM alembic_version"))
            == "0029_architecture_checks"
        )
        await session.execute(
            text(
                "UPDATE discussions SET binding_json = ((binding_json::jsonb - 'pinned') #- '{view,question}')::text"
            )
        )
        await (await session.connection()).run_sync(upgrade, old=False)
        assert (
            await session.scalar(
                text("SELECT archived_at IS NULL FROM document_versions WHERE version_id = :id"),
                {"id": version.version_id},
            )
            is True
        )
    assert await resources.discussions.get(chat.id) == before
    view: ClarificationView | None = await resources.discussions.get_clarifications(chat.id)
    assert view is not None
    assert [d.text for d in view.decisions] == ["Ежедневно"]


@pytest.mark.parametrize("upload_first", [True, False])
async def test_apply_competes_with_document_completion(
    case: Case, monkeypatch: pytest.MonkeyPatch, upload_first: bool
) -> None:
    barrier: TransactionBarrier = TransactionBarrier()
    original_upload: Callable[
        [SqlAlchemyDocumentStore, UUID], Awaitable[DocumentUploadRow | None]
    ] = SqlAlchemyDocumentStore.upload_row
    original_answer: Callable[
        [SqlAnswerReviewStore, UUID, UUID, AnswerClarification], Awaitable[DecisionResult]
    ] = SqlAnswerReviewStore.answer

    async def hold_upload(
        store: SqlAlchemyDocumentStore, operation_id: UUID
    ) -> DocumentUploadRow | None:
        row: DocumentUploadRow | None = await original_upload(store, operation_id)
        if upload_first and row is not None:
            await barrier.hold(store.session)
        return row

    async def hold_answer(
        store: SqlAnswerReviewStore, run_id: UUID, question_id: UUID, command: AnswerClarification
    ) -> DecisionResult:
        if not upload_first:
            await barrier.hold(store.session)
        return await original_answer(store, run_id, question_id, command)

    monkeypatch.setattr(SqlAlchemyDocumentStore, "upload_row", hold_upload)
    monkeypatch.setattr(SqlAnswerReviewStore, "answer", hold_answer)
    command: ApplyAnswer = case.apply()
    outcomes: tuple[
        AnswerEvent | DocumentVersionView | BaseException,
        AnswerEvent | DocumentVersionView | BaseException,
    ] = await barrier.compete(
        case.resources.stores.sessions,
        upload(case.resources, case.version.file_id) if upload_first else case.execute(command),
        (lambda: case.execute(command))
        if upload_first
        else (lambda: upload(case.resources, case.version.file_id)),
    )
    monkeypatch.setattr(SqlAlchemyDocumentStore, "upload_row", original_upload)
    monkeypatch.setattr(SqlAnswerReviewStore, "answer", original_answer)
    uploaded: object = outcomes[0 if upload_first else 1]
    applied: object = outcomes[1 if upload_first else 0]
    assert isinstance(uploaded, DocumentVersionView), outcomes
    assert await case.resources.documents.list_versions(case.version.file_id) == [
        uploaded,
        case.version,
    ]
    state: ClarificationView = await case.state()
    if upload_first:
        assert isinstance(applied, Conflict), outcomes
        assert str(applied) == "stale_question_revision"
        assert state.decisions == []
        assert state.resume_version == 0
        assert (await case.review.get(case.chat_id)).events == (case.proposal,)
        session: AsyncSession
        async with case.resources.stores.sessions() as session:
            assert (
                await session.get(
                    ClarificationOperationRow, (case.version.task_id, command.operation_id)
                )
                is None
            )
    else:
        assert isinstance(applied, AppliedAnswer), outcomes
        assert state.decisions == [applied.receipt]
        assert state.resume_version == 1
        assert applied.receipt.source_versions == (
            SourceVersion(version_id=case.version.version_id, sha256=case.version.sha256),
        )
        reopened: AnswerReviewService = service(
            case.resources, case.resources.stores.actor, case.review.agent
        )
        assert await reopened.execute(case.chat_id, command) == applied
    assert not (await case.review.get(case.chat_id)).current_basis


async def shared_analysis(case: Case) -> UUID:
    peer_run: UUID
    peer_requirement: UUID
    peer_run, peer_requirement = await seed_analysis(case.resources, case.version, None)
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        state: ClarificationRunRow = await store.run(peer_run)
        state.history_id = case.subject.run_id
        state.initialized = True
        store.session.add(
            QuestionLinkRow(
                run_id=peer_run,
                question_id=case.subject.question_id,
                revision=1,
                requirement_ids_json='["' + str(peer_requirement) + '"]',
                sources_json=None,
            )
        )
    return peer_run


@pytest.mark.parametrize("manual_first", [True, False])
async def test_form_and_chat_in_different_analyses_share_revision(
    case: Case, monkeypatch: pytest.MonkeyPatch, manual_first: bool
) -> None:
    peer_run: UUID = await shared_analysis(case)
    manual: AnswerClarification = AnswerClarification(
        operation_id=uuid4(),
        kind="answer",
        text="Ручной ответ из другого анализа",
        basis="Основание формы",
        expected_question_revision=1,
        source_versions=[
            SourceVersion(version_id=case.version.version_id, sha256=case.version.sha256)
        ],
    )
    chat_command: ApplyAnswer = case.apply()
    barrier: TransactionBarrier = TransactionBarrier()
    pause_question(monkeypatch, barrier, peer_run if manual_first else case.subject.run_id)

    async def manual_answer() -> DecisionResult:
        return await case.review.clarifications.answer(peer_run, case.subject.question_id, manual)

    outcomes: tuple[
        AnswerEvent | DecisionResult | BaseException, AnswerEvent | DecisionResult | BaseException
    ] = await barrier.compete(
        case.resources.stores.sessions,
        manual_answer() if manual_first else case.execute(chat_command),
        (lambda: case.execute(chat_command)) if manual_first else manual_answer,
    )
    assert isinstance(outcomes[1], Conflict), outcomes
    assert str(outcomes[1]) == "stale_question_revision"
    decision: DecisionResult
    if manual_first:
        assert isinstance(outcomes[0], DecisionResult), outcomes
        decision = outcomes[0]
        assert await manual_answer() == decision
    else:
        assert isinstance(outcomes[0], AppliedAnswer), outcomes
        decision = outcomes[0].receipt
        assert (
            await service(case.resources, case.resources.stores.actor, case.review.agent).execute(
                case.chat_id, chat_command
            )
            == outcomes[0]
        )
    chat_state: ClarificationView = await case.state()
    peer_state: ClarificationView = await case.review.clarifications.get(peer_run)
    assert chat_state.decisions == peer_state.decisions == [decision]
    assert chat_state.resume_version + peer_state.resume_version == 1
    assert chat_state.questions[0].status == peer_state.questions[0].status == "answered"
    session: AsyncSession
    async with case.resources.stores.sessions() as session:
        rows: list[AnswerReviewRow] = list(
            await session.scalars(
                select(AnswerReviewRow).where(AnswerReviewRow.chat_id == case.chat_id)
            )
        )
        assert len(rows) == (1 if manual_first else 2)
        failed_id: UUID = chat_command.operation_id if manual_first else manual.operation_id
        assert (
            await session.get(ClarificationOperationRow, (case.version.task_id, failed_id)) is None
        )


class QuestionReader(Protocol):
    async def __call__(
        self,
        queries: ClarificationQueries,
        /,
        run_id: UUID,
        question_id: UUID,
        *,
        lock: bool = False,
    ) -> QuestionRevisionRow: ...


def pause_question(
    monkeypatch: pytest.MonkeyPatch, barrier: TransactionBarrier, held_run: UUID
) -> None:
    original_question: QuestionReader = ClarificationQueries.question

    async def hold_revision(
        queries: ClarificationQueries, run_id: UUID, question_id: UUID, *, lock: bool = False
    ) -> QuestionRevisionRow:
        row: QuestionRevisionRow = await original_question(queries, run_id, question_id, lock=lock)
        if lock and run_id == held_run and not barrier.arrived.done():
            await barrier.hold(queries.session)
        return row

    monkeypatch.setattr(ClarificationQueries, "question", hold_revision)


async def test_question_identity_cannot_advance_while_chat_applies(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    barrier: TransactionBarrier = TransactionBarrier()
    pause_question(monkeypatch, barrier, case.subject.run_id)

    async def revise() -> None:
        store: SqlAlchemyClarificationStore
        async with case.resources.clarifications.open() as store:
            identity: QuestionRow | None = await store.session.get(
                QuestionRow, case.subject.question_id, with_for_update=True
            )
            assert identity is not None
            question: ClarificationQuestion = await store.bound_question(
                case.subject.run_id, case.subject.question_id
            )
            question.requirement_basis_fingerprints = {question.requirement_ids[0]: "changed"}
            await store.revise_question(identity, question)

    command: ApplyAnswer = case.apply()
    outcomes: tuple[AnswerEvent | BaseException, BaseException | None] = await barrier.compete(
        case.resources.stores.sessions, case.execute(command), revise
    )
    assert isinstance(outcomes[0], AppliedAnswer), outcomes
    assert outcomes[1] is None
    assert (await case.state()).decisions == [outcomes[0].receipt]
    assert not (await case.review.get(case.chat_id)).current_basis
    assert await case.execute(command) == outcomes[0]
