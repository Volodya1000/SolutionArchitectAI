import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, replace
from functools import partial
from typing import Final
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI

from backend.test_helpers.discussion_resources import Resources, seed_analysis, upload
from backend.test_helpers.sql_store_setup import chat_store_setup
from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.errors.review_errors import ReviewGenerationFailure
from solution_architect_ai.application.errors.structured_errors import StructuredErrorCode
from solution_architect_ai.application.internal.agents.answer_agent import AnswerAgent
from solution_architect_ai.application.internal.agents.assumption_agent import AssumptionAgent
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerAction,
    AnswerEvent,
    AnswerReview,
    AppliedAnswer,
    ApplyAnswer,
    AssumptionProposal,
    PrepareAssumption,
    RefineAssumption,
    RejectAnswer,
    RejectedAnswer,
    VerificationProposal,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView, RunView, StartRun
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    NewRemainder,
    ReplaceAssumption,
    RetainedRemainder,
)
from solution_architect_ai.application.models.inbound.discussion_models import (
    AssumptionSubject,
    CreateDiscussion,
    QuestionSubject,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_commands import (
    ClarificationCommands,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
)
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.discussions.answer_reviews import SqlAnswerReviewStore
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
STATEMENT: Final[str] = (
    "AD подходит только для локального развёртывания. Для облака способ аутентификации ещё не выбран. Ответственный Иван, проверка пилота до запуска. Риск задержки, снижение: пилот."
)


@dataclass(frozen=True)
class Case:
    resources: Resources
    service: AnswerReviewService
    chat_id: UUID
    subject: QuestionSubject
    proposal: AssumptionProposal

    async def state(self) -> ClarificationView:
        return await self.service.clarifications.get(self.subject.run_id)

    async def apply(
        self, chat_id: UUID, proposal: AssumptionProposal | VerificationProposal
    ) -> AppliedAnswer:
        result: AnswerEvent = await self.service.execute(chat_id, apply_command(proposal))
        assert isinstance(result, AppliedAnswer)
        return result

    async def accepted(self) -> DecisionResult:
        return (await self.apply(self.chat_id, self.proposal)).receipt

    async def discuss(
        self, decision: DecisionResult, purpose: str
    ) -> tuple[UUID, AssumptionProposal | VerificationProposal]:
        chat: ChatView = await self.resources.discussions.create(
            CreateDiscussion(
                operation_id=uuid4(),
                subject=AssumptionSubject(
                    kind="assumption",
                    run_id=decision.run_id,
                    decision_id=decision.decision_id,
                    revision=decision.revision,
                ),
            )
        )
        last: UUID = await conversation(
            self.resources,
            chat.id,
            "Иван проверил пилот: вход в локальном AD успешен."
            if purpose == "confirm"
            else "Иван проверил пилот: вход не работает."
            if purpose == "refute"
            else "Иван предлагает ограничить AD офисной сетью, проверка пилотом до запуска.",
        )
        event: AnswerEvent = await self.service.execute(
            chat.id,
            PrepareAssumption.model_validate(
                {
                    "action": "prepare_assumption",
                    "purpose": purpose,
                    "last_message_id": last,
                    "operation_id": uuid4(),
                    "expected_version": 0,
                }
            ),
        )
        assert isinstance(event, (AssumptionProposal, VerificationProposal))
        return chat.id, event


def apply_command(proposal: AssumptionProposal | VerificationProposal) -> ApplyAnswer:
    return ApplyAnswer(
        action="apply",
        operation_id=uuid4(),
        proposal_id=proposal.proposal_id,
        expected_version=proposal.version,
    )


async def conversation(resources: Resources, chat_id: UUID, content: str) -> UUID:
    store: SqlAlchemyStore
    async with chat_store_setup(resources.stores.sessions).open() as store:
        run: RunView = await store.start(
            chat_id, StartRun(command_id=uuid4(), content=content), "fake-chat", "test"
        )
        await store.set_status(run.id, RunStatus.RUNNING)
        await store.append(run.id, "Обсудим точную область и открытый остаток.")
        await store.set_status(run.id, RunStatus.COMPLETED)
        return run.assistant_message_id


@pytest.fixture(name="case")
async def assumption_case(
    discussion_resources: Resources, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[Case]:
    resources: Resources = discussion_resources
    run_id: UUID
    requirement_id: UUID
    run_id, requirement_id = await seed_analysis(resources, await upload(resources), None)
    store: SqlAlchemyClarificationStore
    async with resources.clarifications.open() as store:
        view: ClarificationView = await store.get(run_id)
        question: ClarificationQuestion = ClarificationQuestion(
            id=uuid4(),
            gap_key="authentication",
            text="Как аутентифицировать пользователей?",
            basis="Не выбран способ",
            dependent_decision="Вход пользователей",
            blocking=True,
            requirement_ids=[requirement_id],
            sources=view.requirements[0].sources,
            mandatory_conflict="Требуется проверка обязательного правила",
        )
        await store.save_questions(run_id, [question])
    subject: QuestionSubject = QuestionSubject(
        kind="question", run_id=run_id, question_id=question.id, revision=1
    )
    chat: ChatView = await resources.discussions.create(
        CreateDiscussion(operation_id=uuid4(), subject=subject)
    )
    last: UUID = await conversation(resources, chat.id, STATEMENT)
    monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "32768")
    app: FastAPI = create_app()
    async with app.state.dishka_container:
        agent: AnswerAgent = await app.state.dishka_container.get(AnswerAgent)
        review: AnswerReviewService = AnswerReviewService(
            SqlAlchemyStoreContext(
                resources.stores.sessions,
                partial(SqlAnswerReviewStore, actor=resources.stores.actor),
            ),
            ClarificationService(resources.clarifications, resources.documents),
            resources.stores.actor,
            agent,
            AssumptionAgent(agent.generation),
        )
        event: AnswerEvent = await review.execute(
            chat.id,
            PrepareAssumption(
                action="prepare_assumption",
                purpose="accept",
                operation_id=uuid4(),
                expected_version=0,
                last_message_id=last,
            ),
        )
        assert isinstance(event, AssumptionProposal)
        yield Case(resources, review, chat.id, subject, event)


async def test_initial_refusal_keeps_question_conflict_and_allows_alternative(case: Case) -> None:
    before: ClarificationView = await case.state()
    event: AnswerEvent = await case.service.execute(
        case.chat_id,
        RejectAnswer(
            action="reject",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=case.proposal.proposal_id,
            reason="AD неприменим в облаке, нужен отдельный вариант",
        ),
    )
    assert isinstance(event, RejectedAnswer)
    assert event.author_id == case.resources.stores.actor.id
    assert event.reason == "AD неприменим в облаке, нужен отдельный вариант"
    assert await case.state() == before
    assert before.decisions == []
    assert before.risks == []
    assert before.questions[0].blocks_completion
    last: UUID = await conversation(
        case.resources, case.chat_id, STATEMENT + " Сначала только локальный пилот."
    )
    alternative: AnswerEvent = await case.service.execute(
        case.chat_id,
        PrepareAssumption(
            action="prepare_assumption",
            purpose="accept",
            operation_id=uuid4(),
            expected_version=2,
            last_message_id=last,
        ),
    )
    assert isinstance(alternative, AssumptionProposal)
    assert alternative.previous_id == case.proposal.proposal_id
    assert (await case.state()).decisions == []


async def test_partial_acceptance_is_durable_and_replay_is_immutable(case: Case) -> None:
    command: ApplyAnswer = apply_command(case.proposal)
    events: list[AnswerEvent] = list(
        await asyncio.gather(
            case.service.execute(case.chat_id, command), case.service.execute(case.chat_id, command)
        )
    )
    assert events[0] == events[1]
    event: AnswerEvent = events[0]
    assert isinstance(event, AppliedAnswer)
    state: ClarificationView = await case.state()
    assert state.decisions == [event.receipt]
    assert len(state.risks) == 1
    assert state.risks[0].status == "open"
    assert state.risks[0].decision_id == event.receipt.decision_id
    residual: ClarificationQuestion = next(
        q for q in state.questions if q.id == event.receipt.residual_question_id
    )
    assert residual.text == "Как аутентифицировать облачное развёртывание?"
    assert residual.status == "open"
    assert residual.blocks_completion
    assert residual.parent_question_id == case.subject.question_id
    parent: ClarificationQuestion = next(
        q for q in state.questions if q.id == case.subject.question_id
    )
    assert residual.sources == parent.sources
    assert residual.requirement_ids == parent.requirement_ids
    assert not parent.mandatory_conflict_resolved
    assert parent.blocks_completion
    assert event.receipt.scope == "Только локальное развёртывание"
    assert event.receipt.resolution == "pending"
    restarted: AnswerReviewService = AnswerReviewService(
        case.service.reviews,
        case.service.clarifications,
        case.service.actor,
        case.service.agent,
        case.service.assumption_agent,
    )
    assert await restarted.execute(case.chat_id, command) == event
    assert (await restarted.get(case.chat_id)).events[-1] == event
    with pytest.raises(Conflict, match="operation_payload_changed"):
        await restarted.execute(case.chat_id, command.model_copy(update={"expected_version": 0}))


async def test_revision_preserves_owner_history_receipt_and_open_risk(case: Case) -> None:
    original: DecisionResult = await case.accepted()
    chat_id: UUID
    proposal: AssumptionProposal | VerificationProposal
    chat_id, proposal = await case.discuss(original, "replace")
    assert isinstance(proposal, AssumptionProposal)
    refined: AnswerEvent = await case.service.execute(
        chat_id,
        RefineAssumption(
            action="refine_assumption",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=proposal.proposal_id,
            reason="Область ограничена офисом без доказанного опровержения",
            content=proposal.content.model_copy(
                update={
                    "text": "AD используется только в офисной сети",
                    "scope": "Офисная локальная сеть",
                }
            ),
        ),
    )
    assert isinstance(refined, AssumptionProposal)
    revised: DecisionResult = (await case.apply(chat_id, refined)).receipt
    state: ClarificationView = await case.state()
    assert len(state.decisions) == 1
    assert len(state.risks) == 1
    assert revised.decision_id == original.decision_id
    assert revised.risk_id == original.risk_id
    assert revised.author_id == original.author_id
    assert revised.revision == 2
    assert revised.resolution == "pending"
    assert revised.previous_revisions[0].text == original.text
    assert revised.previous_revisions[0].author_id == original.author_id
    assert state.risks[0].status == "open"
    assert revised.residual_question_id == original.residual_question_id
    assert (await case.service.get(case.chat_id)).events[-1].model_dump()[
        "receipt"
    ] == original.model_dump()


async def test_repeated_rephrasing_retains_one_question_and_can_create_a_new_remainder(
    case: Case,
) -> None:
    original: DecisionResult = await case.accepted()
    decision: DecisionResult = original
    before: ClarificationView = await case.state()
    residual: ClarificationQuestion = next(
        q for q in before.questions if q.id == original.residual_question_id
    )
    historical: str = residual.model_dump_json()
    for number, text in enumerate(
        [
            "Какой вход нужен для облака?",
            "Как проверять облачный вход?",
            "Как проверять облачный вход?",
        ],
        start=1,
    ):
        chat_id: UUID
        proposal: AssumptionProposal | VerificationProposal
        chat_id, proposal = await case.discuss(decision, "replace")
        assert isinstance(proposal, AssumptionProposal)
        refined: AnswerEvent = await case.service.execute(
            chat_id,
            RefineAssumption(
                action="refine_assumption",
                operation_id=uuid4(),
                expected_version=proposal.version,
                proposal_id=proposal.proposal_id,
                reason="Тот же облачный остаток, уточнение формулировки",
                content=proposal.content.model_copy(
                    update={
                        "open_remainder": None,
                        "remainder": RetainedRemainder(
                            kind="retain",
                            question_id=residual.id,
                            expected_revision=residual.revision,
                            text=text,
                        ),
                    }
                ),
            ),
        )
        assert isinstance(refined, AssumptionProposal)
        command: ApplyAnswer = apply_command(refined)
        event: AnswerEvent = await case.service.execute(chat_id, command)
        assert isinstance(event, AppliedAnswer)
        decision = event.receipt
        assert await case.service.execute(chat_id, command) == event
        state: ClarificationView = await case.state()
        assert len(state.questions) == 2
        assert len(state.decisions) == len(state.risks) == 1
        residual = next(q for q in state.questions if q.id == original.residual_question_id)
        assert residual.text == text
        assert residual.revision == min(number + 1, 3)
        assert residual.status == "open"
        assert residual.blocks_completion
        assert residual.sources == before.questions[0].sources
        assert decision.residual_question_id == original.residual_question_id
        assert decision.revision == number + 1
        assert decision.author_id == original.author_id
        assert decision.risk_id == original.risk_id
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        assert (await store.question_revision(residual.id, 1)).snapshot_json == historical
    chat_id, proposal = await case.discuss(decision, "replace")
    assert isinstance(proposal, AssumptionProposal)
    refined = await case.service.execute(
        chat_id,
        RefineAssumption(
            action="refine_assumption",
            operation_id=uuid4(),
            expected_version=proposal.version,
            proposal_id=proposal.proposal_id,
            reason="Появился новый несогласованный предмет",
            content=proposal.content.model_copy(
                update={
                    "open_remainder": None,
                    "remainder": NewRemainder(
                        kind="new", text="Как аутентифицировать удалённых сотрудников офиса?"
                    ),
                }
            ),
        ),
    )
    assert isinstance(refined, AssumptionProposal)
    decision = (await case.apply(chat_id, refined)).receipt
    state = await case.state()
    assert len(state.questions) == 3
    assert next(q for q in state.questions if q.id == residual.id) == residual
    residual = next(q for q in state.questions if q.id == decision.residual_question_id)
    assert residual.id != original.residual_question_id
    assert residual.text == "Как аутентифицировать удалённых сотрудников офиса?"
    assert residual.status == "open"
    assert residual.parent_question_id == original.question_id
    assert decision.previous_revisions[-1].residual_question_id == original.residual_question_id
    assert (await case.service.get(case.chat_id)).events[-1].model_dump()[
        "receipt"
    ] == original.model_dump()


@pytest.mark.parametrize("target", ["unknown", "parent", "stale", "closed"])
async def test_retain_rejects_invalid_question_without_changing_state(
    case: Case, target: str
) -> None:
    original: DecisionResult = await case.accepted()
    state: ClarificationView = await case.state()
    residual: ClarificationQuestion = next(
        q for q in state.questions if q.id == original.residual_question_id
    )
    store: SqlAlchemyClarificationStore
    if target == "closed":
        async with case.resources.clarifications.open() as store:
            await store.answer(
                original.run_id,
                residual.id,
                AnswerClarification(
                    operation_id=uuid4(),
                    expected_question_revision=1,
                    source_versions=list(original.source_versions),
                    kind="answer",
                    text="Облачный вход согласован",
                    basis="Ответ архитектора",
                ),
            )
    state = await case.state()
    assert original.assumption is not None
    command: ReplaceAssumption = ReplaceAssumption(
        operation_id=uuid4(),
        expected_revision=original.revision,
        reason="Уточнение остатка",
        text=original.text,
        basis=original.basis,
        assumption=original.assumption,
        scope="Локально",
        remainder=RetainedRemainder(
            kind="retain",
            question_id=uuid4()
            if target == "unknown"
            else original.question_id
            if target == "parent"
            else residual.id,
            expected_revision=2 if target == "stale" else 1,
            text="Уточнённый облачный вопрос",
        ),
    )
    with pytest.raises(Conflict, match="stale_question_revision"):
        async with case.resources.clarifications.open() as store:
            await ClarificationCommands(store).replace(original.decision_id, command)
    assert await case.state() == state


@pytest.mark.parametrize(
    ("purpose", "resolution", "risk"),
    [("confirm", "confirmed", "closed"), ("refute", "rejected", "realized")],
)
async def test_verified_outcome_changes_state_and_keeps_remainder(
    case: Case, purpose: str, resolution: str, risk: str
) -> None:
    original: DecisionResult = await case.accepted()
    chat_id: UUID
    proposal: AssumptionProposal | VerificationProposal
    chat_id, proposal = await case.discuss(original, purpose)
    assert isinstance(proposal, VerificationProposal)
    before: ClarificationView = await case.state()
    assert before.decisions[0].resolution == "pending"
    assert before.risks[0].status == "open"
    result: DecisionResult = (await case.apply(chat_id, proposal)).receipt
    after: ClarificationView = await case.state()
    assert result.resolution == resolution
    assert after.decisions[0].resolution == resolution
    assert after.risks[0].status == risk
    assert result.resolution_reason == proposal.content.evidence
    assert result.resolved_by == case.service.actor.id
    assert next(
        q for q in after.questions if q.id == original.residual_question_id
    ).blocks_completion
    assert next(q for q in after.questions if q.id == original.question_id).status == "open"


async def test_cancel_verification_does_not_resolve_assumption(case: Case) -> None:
    original: DecisionResult = await case.accepted()
    chat_id: UUID
    proposal: AssumptionProposal | VerificationProposal
    chat_id, proposal = await case.discuss(original, "refute")
    before: ClarificationView = await case.state()
    await case.service.execute(
        chat_id,
        RejectAnswer(
            action="reject",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=proposal.proposal_id,
            reason="Результат пилота требует повторной проверки",
        ),
    )
    assert await case.state() == before


async def test_concurrent_revision_and_verification_have_one_winner(case: Case) -> None:
    original: DecisionResult = await case.accepted()
    revision_chat: UUID
    verification_chat: UUID
    replacement: AssumptionProposal | VerificationProposal
    verification: AssumptionProposal | VerificationProposal
    revision_chat, replacement = await case.discuss(original, "replace")
    verification_chat, verification = await case.discuss(original, "confirm")
    outcomes: list[AnswerEvent | BaseException] = list(
        await asyncio.wait_for(
            asyncio.gather(
                case.service.execute(revision_chat, apply_command(replacement)),
                case.service.execute(verification_chat, apply_command(verification)),
                return_exceptions=True,
            ),
            timeout=10,
        )
    )
    assert sum(isinstance(o, AppliedAnswer) for o in outcomes) == 1
    assert sum(isinstance(o, Conflict) for o in outcomes) == 1
    state: ClarificationView = await case.state()
    assert len(state.decisions) == 1
    assert len(state.risks) == 1
    assert state.decisions[0].revision == 2
    histories: list[AnswerReview] = list(
        await asyncio.gather(case.service.get(revision_chat), case.service.get(verification_chat))
    )
    assert sorted(len(review.events) for review in histories) == [1, 2]


async def test_stale_accepted_sources_prevent_verification_but_allow_cancellation(
    case: Case,
) -> None:
    original: DecisionResult = await case.accepted()
    chat_id: UUID
    proposal: AssumptionProposal | VerificationProposal
    chat_id, proposal = await case.discuss(original, "confirm")
    before: ClarificationView = await case.state()
    file_id: UUID | None = before.questions[0].sources[0].file_id
    assert file_id is not None
    await upload(case.resources, file_id)
    with pytest.raises(Conflict, match="stale_question_revision"):
        await case.service.execute(chat_id, apply_command(proposal))
    assert await case.state() == before
    await case.service.execute(
        chat_id,
        RejectAnswer(
            action="reject",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=proposal.proposal_id,
            reason="Источники изменились, результат требует нового рассмотрения",
        ),
    )
    assert await case.state() == before


async def test_competing_acceptances_create_one_decision_risk_and_remainder(case: Case) -> None:
    chat: ChatView = await case.resources.discussions.create(
        CreateDiscussion(operation_id=uuid4(), subject=case.subject)
    )
    last: UUID = await conversation(case.resources, chat.id, STATEMENT)
    other: AnswerEvent = await case.service.execute(
        chat.id,
        PrepareAssumption(
            action="prepare_assumption",
            purpose="accept",
            operation_id=uuid4(),
            expected_version=0,
            last_message_id=last,
        ),
    )
    assert isinstance(other, AssumptionProposal)
    outcomes: list[AnswerEvent | BaseException] = list(
        await asyncio.wait_for(
            asyncio.gather(
                case.service.execute(case.chat_id, apply_command(case.proposal)),
                case.service.execute(chat.id, apply_command(other)),
                return_exceptions=True,
            ),
            timeout=10,
        )
    )
    assert sum(isinstance(event, AppliedAnswer) for event in outcomes) == 1
    assert sum(isinstance(event, Conflict) for event in outcomes) == 1
    state: ClarificationView = await case.state()
    assert len(state.decisions) == 1
    assert len(state.risks) == 1
    assert len(state.questions) == 2
    assert state.resume_version == 1


class FailingReviewStore(SqlAnswerReviewStore):
    def append(self, chat_id: UUID, command: AnswerAction, event: AnswerEvent) -> None:
        if isinstance(event, AppliedAnswer):
            raise RuntimeError("simulated receipt write failure")
        super().append(chat_id, command, event)


@pytest.mark.parametrize("purpose", ["accept", "retain"])
async def test_receipt_failure_rolls_back_decision_risk_residual_and_continuation(
    case: Case,
    purpose: str,
) -> None:
    chat_id: UUID = case.chat_id
    proposal: AssumptionProposal | VerificationProposal = case.proposal
    if purpose == "retain":
        original: DecisionResult = await case.accepted()
        chat_id, proposal = await case.discuss(original, "replace")
        assert isinstance(proposal, AssumptionProposal)
        assert original.residual_question_id is not None
        refined: AnswerEvent = await case.service.execute(
            chat_id,
            RefineAssumption(
                action="refine_assumption",
                operation_id=uuid4(),
                expected_version=proposal.version,
                proposal_id=proposal.proposal_id,
                reason="Переформулирован тот же остаток",
                content=proposal.content.model_copy(
                    update={
                        "open_remainder": None,
                        "remainder": RetainedRemainder(
                            kind="retain",
                            question_id=original.residual_question_id,
                            expected_revision=1,
                            text="Как проверять облачный вход?",
                        ),
                    }
                ),
            ),
        )
        assert isinstance(refined, AssumptionProposal)
        proposal = refined
    before: ClarificationView = await case.state()
    faulty: AnswerReviewService = AnswerReviewService(
        SqlAlchemyStoreContext(
            case.resources.stores.sessions, partial(FailingReviewStore, actor=case.service.actor)
        ),
        case.service.clarifications,
        case.service.actor,
        case.service.agent,
        case.service.assumption_agent,
    )
    command: ApplyAnswer = apply_command(proposal)
    with pytest.raises(RuntimeError, match="simulated receipt write failure"):
        await faulty.execute(chat_id, command)
    assert await case.state() == before
    assert len((await case.service.get(chat_id)).events) == proposal.version
    result: AnswerEvent = await case.service.execute(chat_id, command)
    assert isinstance(result, AppliedAnswer)
    assert len((await case.state()).risks) == 1


async def test_partial_acceptance_links_residual_to_each_analysis_with_its_own_requirements(
    case: Case,
) -> None:
    store: SqlAlchemyClarificationStore
    before: ClarificationView = await case.state()
    source_id: UUID | None = before.questions[0].sources[0].version_id
    assert source_id is not None
    version: DocumentVersionView = await case.resources.documents.get_version(source_id)
    run_id: UUID
    requirement_id: UUID
    run_id, requirement_id = await seed_analysis(case.resources, version, None)
    async with case.resources.clarifications.open() as store:
        linked_state: ClarificationRunRow = await store.run(run_id, lock=True)
        linked_state.history_id = before.history_id
        question: ClarificationQuestion = before.questions[0].model_copy(
            update={"requirement_ids": [requirement_id]}
        )
        await store.save_questions(run_id, [question])
    accepted: DecisionResult = await case.accepted()
    async with case.resources.clarifications.open() as store:
        second: ClarificationView = await store.get(run_id)
    residual: ClarificationQuestion = next(
        q for q in second.questions if q.id == accepted.residual_question_id
    )
    assert residual.requirement_ids == [requirement_id]
    assert residual.sources == question.sources
    assert residual.blocks_completion
    assert second.resume_version == 1
    assert accepted.assumption is not None
    command: ReplaceAssumption = ReplaceAssumption(
        operation_id=uuid4(),
        expected_revision=accepted.revision,
        reason="Уточнение облачного остатка",
        text=accepted.text,
        basis=accepted.basis,
        assumption=accepted.assumption,
        scope="Локально",
        remainder=RetainedRemainder(
            kind="retain",
            question_id=residual.id,
            expected_revision=1,
            text="Как проверять вход в облаке?",
        ),
    )
    async with case.resources.clarifications.open() as store:
        revised: DecisionResult = await ClarificationCommands(store).replace(
            accepted.decision_id, command
        )
    async with case.resources.clarifications.open() as store:
        second = await store.get(run_id)
    updated: ClarificationQuestion = next(q for q in second.questions if q.id == residual.id)
    assert revised.residual_question_id == residual.id
    assert updated.revision == 2
    assert updated.requirement_ids == [requirement_id]
    assert updated.sources == residual.sources
    assert updated.text == "Как проверять вход в облаке?"
    assert updated.blocks_completion
    assert second.resume_version == 2


async def test_initial_refusal_remains_available_after_analysis_failure(case: Case) -> None:
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        extraction: ExtractionRow = await store.extraction(case.subject.run_id, lock=True)
        snapshot: ExtractionView = ExtractionView.model_validate_json(extraction.snapshot_json)
        snapshot.status = RunStatus.FAILED
        extraction.status = RunStatus.FAILED
        extraction.snapshot_json = snapshot.model_dump_json()
    before: ClarificationView = await case.state()
    event: AnswerEvent = await case.service.execute(
        case.chat_id,
        RejectAnswer(
            action="reject",
            operation_id=uuid4(),
            proposal_id=case.proposal.proposal_id,
            expected_version=1,
            reason="Отклоняю предложение после сбоя анализа",
        ),
    )
    assert isinstance(event, RejectedAnswer)
    assert await case.state() == before
    assert before.decisions == []
    assert before.risks == []


async def test_context_overflow_keeps_input_and_all_subject_records_unchanged(case: Case) -> None:
    last: UUID = await conversation(case.resources, case.chat_id, "Иван уточняет: только локально")
    before: ClarificationView = await case.state()
    reviews: AnswerReview = await case.service.get(case.chat_id)
    generation: ReviewGeneration = case.service.assumption_agent.generation
    constrained: ReviewGeneration = ReviewGeneration(
        generation.generator,
        replace(generation.policy, profile=replace(generation.policy.profile, input_limit=1024)),
        generation.capacity,
    )
    review: AnswerReviewService = AnswerReviewService(
        case.service.reviews,
        case.service.clarifications,
        case.service.actor,
        case.service.agent,
        AssumptionAgent(constrained),
    )
    with pytest.raises(ReviewGenerationFailure) as caught:
        await review.execute(
            case.chat_id,
            PrepareAssumption(
                action="prepare_assumption",
                operation_id=uuid4(),
                expected_version=len(reviews.events),
                last_message_id=last,
                purpose="accept",
            ),
        )
    assert caught.value.reason == StructuredErrorCode.CONTEXT_TOO_LARGE
    assert caught.value.context_size is not None
    assert caught.value.context_size.estimated > caught.value.context_size.available
    assert await case.state() == before
    assert await review.get(case.chat_id) == reviews


async def test_replace_without_an_existing_child_creates_one_new_open_revision(case: Case) -> None:
    initial: AnswerEvent = await case.service.execute(
        case.chat_id,
        RefineAssumption(
            action="refine_assumption",
            operation_id=uuid4(),
            expected_version=case.proposal.version,
            proposal_id=case.proposal.proposal_id,
            reason="Облачное развёртывание пока не рассматривается",
            content=case.proposal.content.model_copy(
                update={"open_remainder": None, "remainder": None}
            ),
        ),
    )
    assert isinstance(initial, AssumptionProposal)
    original: DecisionResult = (await case.apply(case.chat_id, initial)).receipt
    assert original.residual_question_id is None
    assert len((await case.state()).questions) == 1
    chat_id: UUID
    proposal: AssumptionProposal | VerificationProposal
    chat_id, proposal = await case.discuss(original, "replace")
    assert isinstance(proposal, AssumptionProposal)
    remainder: NewRemainder = NewRemainder(kind="new", text="Как проверять вход вне офиса?")
    updated: AnswerEvent = await case.service.execute(
        chat_id,
        RefineAssumption(
            action="refine_assumption",
            operation_id=uuid4(),
            expected_version=proposal.version,
            proposal_id=proposal.proposal_id,
            reason="Ограничение до офиса оставляет удалённый доступ открытым",
            content=proposal.content.model_copy(
                update={
                    "open_remainder": None,
                    "remainder": remainder,
                    "scope": "Только офисная сеть",
                }
            ),
        ),
    )
    assert isinstance(updated, AssumptionProposal)
    decision: DecisionResult = (await case.apply(chat_id, updated)).receipt
    state: ClarificationView = await case.state()
    assert decision.decision_id == original.decision_id
    assert decision.revision == original.revision + 1
    assert decision.scope == "Только офисная сеть"
    assert len(state.questions) == 2
    child: ClarificationQuestion = next(
        q for q in state.questions if q.id == decision.residual_question_id
    )
    assert child.id != original.question_id
    assert child.parent_question_id == original.question_id
    assert (child.status, child.text, child.revision) == ("open", remainder.text, 1)
