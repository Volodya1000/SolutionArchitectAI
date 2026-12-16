import asyncio
from dataclasses import replace
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from backend.test_helpers.clarification_commands import seed_run, wait_for_database_lock
from backend.test_helpers.sql_store_setup import SqlStoreSetup, clarification_store_setup
from solution_architect_ai.application.errors.chat_errors import Conflict, Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    AssumptionDetails,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    ReplaceAssumption,
    ResolveAssumption,
    RiskView,
)
from solution_architect_ai.application.models.inbound.mitigation_review import (
    ConfirmMitigation,
    MitigationContent,
    MitigationEvent,
    MitigationReview,
    ProposeMitigation,
    RefineMitigation,
    RejectMitigation,
)
from solution_architect_ai.persistence.clarifications.clarification_commands import (
    ClarificationCommands,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    DecisionRow,
    QuestionLinkRow,
    QuestionRow,
)
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
type Stores = SqlStoreSetup[SqlAlchemyClarificationStore]


@pytest.fixture(name="proposed")
async def proposed_fixture(decision_stores: Stores) -> MitigationEvent:
    run_id: UUID = uuid4()
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="scope",
        text="Which directory?",
        basis="BRD",
        dependent_decision="Directory",
        blocking=True,
        requirement_ids=[uuid4()],
        sources=[],
    )
    await seed_run(decision_stores, run_id, question)
    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        decision: DecisionResult = await store.answer(
            run_id,
            question.id,
            AnswerClarification(
                operation_id=uuid4(),
                expected_question_revision=1,
                source_versions=[],
                kind="assumption",
                text="Local directory",
                basis="Pilot",
                assumption=AssumptionDetails(
                    responsible="IT",
                    verification_condition="Inventory",
                    consequences="Lockout",
                    mitigation="Local accounts",
                ),
            ),
        )
    assert decision.risk_id is not None
    async with decision_stores.open() as store:
        return await store.mitigation_reviews(decision.risk_id).execute(
            ProposeMitigation(
                operation_id=uuid4(),
                action="propose",
                decision_id=decision.decision_id,
                expected_version=0,
                expected_risk_revision=1,
                expected_decision_revision=1,
                content=MitigationContent(
                    mitigation="Audit membership", rationale="Limit access", scope="Employees"
                ),
            ),
        )


def confirm(event: MitigationEvent) -> ConfirmMitigation:
    return ConfirmMitigation(
        action="confirm",
        operation_id=uuid4(),
        expected_version=event.version,
        proposal_id=event.proposal.proposal_id,
        decision_id=event.proposal.before.decision.decision_id,
        expected_decision_revision=1,
        expected_risk_revision=1,
    )


async def test_confirm_only_exact_server_revision_preserves_assumption_and_replays(
    decision_stores: Stores, proposed: MitigationEvent
) -> None:
    risk: RiskView = proposed.proposal.before.risk
    decision: DecisionResult = proposed.proposal.before.decision
    refine: RefineMitigation = RefineMitigation(
        action="refine",
        operation_id=uuid4(),
        expected_version=1,
        proposal_id=proposed.proposal.proposal_id,
        decision_id=decision.decision_id,
        expected_decision_revision=1,
        expected_risk_revision=1,
        content=MitigationContent(
            mitigation="Weekly audit", rationale="Stale credentials", scope="Pilot"
        ),
    )
    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        initial: ClarificationView = await store.get(decision.run_id)
        edited: MitigationEvent = await store.mitigation_reviews(risk.id).execute(refine)
    assert edited.proposal.proposal_id != proposed.proposal.proposal_id
    command: ConfirmMitigation = confirm(edited)
    async with decision_stores.open() as store:
        assert await store.get(decision.run_id) == initial
        with pytest.raises(Conflict, match="mitigation_review_changed"):
            await store.mitigation_reviews(risk.id).execute(
                confirm(proposed).model_copy(update={"expected_version": 2})
            )
        with pytest.raises(Conflict, match="stale_mitigation_basis"):
            await store.mitigation_reviews(risk.id).execute(
                command.model_copy(update={"expected_risk_revision": 2})
            )
        receipt: MitigationEvent = await store.mitigation_reviews(risk.id).execute(command)
    assert receipt.author_id == decision_stores.actor.id
    assert receipt.author == decision_stores.actor.name
    assert receipt.proposal == edited.proposal
    assert receipt.result == RiskView(
        id=risk.id,
        decision_id=decision.decision_id,
        revision=2,
        consequences="Lockout",
        mitigation="Weekly audit",
        status="open",
    )
    async with decision_stores.open() as store:
        assert await store.mitigation_reviews(risk.id).execute(command) == receipt
        assert await store.mitigation_reviews(risk.id).execute(refine) == edited
        with pytest.raises(Conflict, match="operation_payload_changed"):
            await store.mitigation_reviews(risk.id).execute(
                command.model_copy(update={"expected_version": 3})
            )
        view: ClarificationView = await store.get(decision.run_id)
        assert view.risks == [receipt.result]
        assert view.decisions == [decision]
        assert view.questions == initial.questions
        assert view.resume_version == initial.resume_version
        assert (await store.mitigation_reviews(risk.id).get()).events == (proposed, edited, receipt)
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ConfirmMitigation.model_validate(command.model_dump() | {"mitigation": "injected"})


async def test_rollback_and_rejection_do_not_modify_risk(
    decision_stores: Stores, proposed: MitigationEvent
) -> None:
    risk: RiskView = proposed.proposal.before.risk
    store: SqlAlchemyClarificationStore

    async def fail_after_write() -> None:
        store: SqlAlchemyClarificationStore
        async with decision_stores.open() as store:
            await store.mitigation_reviews(risk.id).execute(confirm(proposed))
            await store.session.flush()
            raise RuntimeError("rollback")

    with pytest.raises(RuntimeError, match="rollback"):
        await fail_after_write()
    async with decision_stores.open() as store:
        event: MitigationEvent = await store.mitigation_reviews(risk.id).execute(
            RejectMitigation(
                operation_id=uuid4(),
                action="reject",
                proposal_id=proposed.proposal.proposal_id,
                expected_version=1,
                decision_id=risk.decision_id,
                expected_decision_revision=1,
                expected_risk_revision=1,
                reason="Scope too broad",
            ),
        )
    async with decision_stores.open() as store:
        review: MitigationReview = await store.mitigation_reviews(risk.id).get()
        assert review.events == (proposed, event)
        assert review.events[-1].reason == "Scope too broad"
        assert review.current == proposed.proposal.before
        with pytest.raises(Conflict, match="mitigation_review_changed"):
            await store.mitigation_reviews(risk.id).execute(confirm(proposed))


async def test_replay_requires_task_and_writer(
    decision_stores: Stores, proposed: MitigationEvent
) -> None:
    risk: RiskView = proposed.proposal.before.risk
    command: ConfirmMitigation = confirm(proposed)
    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        receipt: MitigationEvent = await store.mitigation_reviews(risk.id).execute(command)
    reader: Stores = clarification_store_setup(
        decision_stores.sessions, replace(decision_stores.actor, can_write=False)
    )
    async with reader.open() as store:
        readonly: MitigationReview = await store.mitigation_reviews(risk.id).get()
        assert readonly.events[-1] == receipt
        assert not readonly.available
        with pytest.raises(PermissionDenied):
            await store.mitigation_reviews(risk.id).execute(command)
    foreign: Stores = clarification_store_setup(
        decision_stores.sessions, replace(decision_stores.actor, workspace_id=uuid4())
    )
    async with foreign.open() as store:
        with pytest.raises(Missing):
            await store.mitigation_reviews(risk.id).get()
        with pytest.raises(Missing):
            await store.mitigation_reviews(risk.id).execute(command)
    other: Stores = clarification_store_setup(
        decision_stores.sessions, replace(decision_stores.actor, task_id=uuid4())
    )
    async with other.open() as store:
        with pytest.raises(Missing):
            await store.mitigation_reviews(risk.id).get()
        with pytest.raises(Missing):
            await store.mitigation_reviews(risk.id).execute(command)


@pytest.mark.parametrize("change", ["confirm", "reject", "replace", "mitigation"])
async def test_waiting_confirmation_rechecks_basis_under_lock(
    decision_stores: Stores, proposed: MitigationEvent, change: str
) -> None:
    risk: RiskView = proposed.proposal.before.risk
    decision: DecisionResult = proposed.proposal.before.decision
    attempted: asyncio.Future[int] = asyncio.get_running_loop().create_future()

    async def contender() -> None:
        waiting: SqlAlchemyClarificationStore
        async with decision_stores.open() as waiting:
            pid: int | None = await waiting.session.scalar(select(func.pg_backend_pid()))
            assert pid is not None
            attempted.set_result(pid)
            await waiting.mitigation_reviews(risk.id).execute(confirm(proposed))

    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        await store.extraction(decision.run_id, lock=True)
        task: asyncio.Task[None] = asyncio.create_task(contender())
        async with asyncio.timeout(4):
            await wait_for_database_lock(decision_stores, await attempted)
        if change == "replace":
            assert decision.assumption is not None
            await ClarificationCommands(store).replace(
                risk.decision_id,
                ReplaceAssumption(
                    operation_id=uuid4(),
                    expected_revision=1,
                    text="Only HQ",
                    basis="Board",
                    scope="Local",
                    reason="Narrower scope",
                    assumption=decision.assumption,
                ),
            )
        elif change == "mitigation":
            await store.mitigation_reviews(risk.id).execute(confirm(proposed))
        else:
            await store.resolve(
                risk.decision_id,
                ResolveAssumption(
                    operation_id=uuid4(),
                    expected_revision=1,
                    resolution="reject" if change == "reject" else "confirm",
                    reason="Inventory",
                ),
            )
    with pytest.raises(
        Conflict,
        match="mitigation_review_changed" if change == "mitigation" else "stale_mitigation_basis",
    ):
        await task
    async with decision_stores.open() as store:
        review: MitigationReview = await store.mitigation_reviews(risk.id).get()
        assert review.stale == (change != "mitigation")
        assert review.current.risk.revision == 2
        assert review.current.risk.mitigation == (
            "Audit membership" if change == "mitigation" else "Local accounts"
        )
        assert len(review.events) == (2 if change == "mitigation" else 1)


async def test_shared_question_changed_while_waiting_for_confirmation(
    decision_stores: Stores, proposed: MitigationEvent
) -> None:
    basis: DecisionResult = proposed.proposal.before.decision
    risk: RiskView = proposed.proposal.before.risk
    attempted: asyncio.Future[int] = asyncio.get_running_loop().create_future()

    async def contender() -> None:
        waiting: SqlAlchemyClarificationStore
        async with decision_stores.open() as waiting:
            pid: int | None = await waiting.session.scalar(select(func.pg_backend_pid()))
            assert pid is not None
            attempted.set_result(pid)
            await waiting.mitigation_reviews(risk.id).execute(confirm(proposed))

    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        identity: QuestionRow | None = await store.session.get(
            QuestionRow, basis.question_id, with_for_update=True
        )
        assert identity is not None
        question: ClarificationQuestion = await store.bound_question(
            basis.run_id, basis.question_id
        )
        question.previous_basis = question.basis
        question.basis = "Changed in another extraction"
        question.requirement_basis_fingerprints = {question.requirement_ids[0]: "new"}
        await store.revise_question(identity, question)
        assert identity.revision == 2
        task: asyncio.Task[None] = asyncio.create_task(contender())
        async with asyncio.timeout(4):
            await wait_for_database_lock(decision_stores, await attempted)
    with pytest.raises(Conflict, match="stale_mitigation_basis"):
        await task
    async with decision_stores.open() as store:
        review: MitigationReview = await store.mitigation_reviews(risk.id).get()
        assert review.stale
        assert not review.available
        assert review.events == (proposed,)
        assert review.current.risk == risk


@pytest.mark.parametrize("changed", ["history", "link"])
async def test_confirmation_requires_origin_link_and_history(
    decision_stores: Stores, proposed: MitigationEvent, changed: str
) -> None:
    basis: DecisionResult = proposed.proposal.before.decision
    risk: RiskView = proposed.proposal.before.risk
    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        if changed == "history":
            state: ClarificationRunRow = await store.run(basis.run_id)
            state.history_id = uuid4()
        else:
            link: QuestionLinkRow | None = await store.session.get(
                QuestionLinkRow, (basis.run_id, basis.question_id)
            )
            assert link is not None
            link.revision += 1
    async with decision_stores.open() as store:
        with pytest.raises(Conflict, match="stale_mitigation_basis"):
            await store.mitigation_reviews(risk.id).execute(confirm(proposed))


async def test_mismatched_decision_snapshot_is_never_applied(
    decision_stores: Stores, proposed: MitigationEvent
) -> None:
    basis: DecisionResult = proposed.proposal.before.decision
    risk: RiskView = proposed.proposal.before.risk
    store: SqlAlchemyClarificationStore
    async with decision_stores.open() as store:
        row: DecisionRow | None = await store.session.get(DecisionRow, basis.decision_id)
        assert row is not None
        row.snapshot_json = basis.model_copy(update={"run_id": uuid4()}).model_dump_json()
    async with decision_stores.open() as store:
        with pytest.raises(StoredExtractionCorrupt):
            await store.mitigation_reviews(risk.id).execute(confirm(proposed))
