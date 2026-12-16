import asyncio
from collections.abc import AsyncGenerator
from typing import Final
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.clarification_commands import wait_for_database_lock
from backend.test_helpers.clarification_history import seed_analysis as reuse_analysis_history
from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.discussion_resources import Resources, seed_analysis, upload
from backend.test_helpers.requirement_refinement import (
    Case,
    change_secondary_source,
    dependent_proposal,
    prepare_refinement_case,
)
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumDecisionPin,
    BrdAddendumView,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    AssumptionDetails,
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    ResolveAssumption,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.discussion_models import (
    CreateDiscussion,
    RequirementSubject,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    AcceptRefinement,
    PrepareRefinement,
    RefinementEvent,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="case")
async def refinement_case(
    discussion_resources: Resources, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[Case]:
    async with prepare_refinement_case(discussion_resources, monkeypatch) as case:
        yield case


async def proposal_basis(
    case: Case, chat_id: UUID, selection: DiscussionSelection, *, lock: bool
) -> DiscussionBasis:
    actor: ActorContext = case.resources.stores.actor
    assert actor.workspace_id is not None
    session: AsyncSession
    async with case.resources.stores.sessions() as session, session.begin():
        store: SqlAlchemyProposalStore = SqlAlchemyProposalStore(
            session, actor=actor, workspace_id=actor.workspace_id
        )
        return await store.discussion_basis(chat_id, selection, lock=lock)


async def test_proposal_rechecks_unshared_source_of_related_refinement(case: Case) -> None:
    secondary: DocumentVersionView
    _accepted: RefinementEvent
    chat_id: UUID
    proposal: RefinementEvent
    secondary, _accepted, chat_id, proposal = await dependent_proposal(case)
    approved: RefinementEvent = await case.service.execute(
        chat_id,
        AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=proposal.proposal_id,
        ),
    )
    assert approved.receipt is not None
    selection: DiscussionSelection = DiscussionSelection(
        run_id=proposal.basis.analysis.run_id,
        requirement_id=proposal.basis.requirement_id,
        refinement_id=approved.receipt.id,
        revision=1,
    )
    basis: DiscussionBasis = await proposal_basis(case, chat_id, selection, lock=False)
    assert basis.refinement == approved.receipt
    assert basis.addendum is None
    assert basis.decisions == ()
    expected: tuple[DocumentVersionView, ...] = tuple(
        sorted((case.version, secondary), key=lambda version: version.version_id)
    )
    assert basis.source_versions == tuple(
        SourceVersion(version_id=version.version_id, sha256=version.sha256) for version in expected
    )
    await change_secondary_source(case.resources, secondary)
    with pytest.raises(ArchitectureFailure) as failure:
        await proposal_basis(case, chat_id, selection, lock=True)
    assert failure.value.code == "proposal_source_changed"


async def test_proposal_requires_origin_and_exact_installed_addendum(case: Case) -> None:
    command: SaveBrdAddendum = await case.save_command()
    saved: BrdAddendumView = await case.addendums.save(case.version.version_id, command)
    selection: DiscussionSelection = DiscussionSelection(
        run_id=case.proposal.basis.analysis.run_id,
        requirement_id=case.proposal.basis.requirement_id,
        refinement_id=command.refinements[0].refinement_id,
        revision=1,
        addendum_id=saved.id,
        addendum_sha256=saved.sha256,
    )
    another_chat: ChatView = await case.resources.discussions.create(
        CreateDiscussion(
            operation_id=uuid4(),
            subject=RequirementSubject(
                kind="requirement", run_id=selection.run_id, requirement_id=selection.requirement_id
            ),
        )
    )
    with pytest.raises(ArchitectureFailure) as failure:
        await proposal_basis(case, another_chat.id, selection, lock=False)
    assert failure.value.code == "proposal_refinement_changed"
    changed: DiscussionSelection = selection.model_copy(update={"addendum_sha256": "0" * 64})
    with pytest.raises(ArchitectureFailure) as failure:
        await proposal_basis(case, case.chat_id, changed, lock=False)
    assert failure.value.code == "proposal_addendum_changed"
    basis: DiscussionBasis = await proposal_basis(case, case.chat_id, selection, lock=True)
    assert basis.addendum == saved
    assert basis.refinement == saved.refinements[0].refinement


async def approved_with_assumption(case: Case) -> tuple[DecisionResult, DiscussionSelection]:
    run_id: UUID = case.proposal.basis.analysis.run_id
    requirement_id: UUID = case.proposal.basis.requirement_id
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="pilot-scope",
        text="Which reports can we publish?",
        basis="Unclear rollout date",
        dependent_decision="Publication schedule",
        blocking=True,
        requirement_ids=[requirement_id],
        sources=case.proposal.basis.sources,
    )
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        await store.save_questions(run_id, [question])
        answer: DecisionResult = await store.answer(
            run_id,
            question.id,
            AnswerClarification(
                operation_id=uuid4(),
                expected_question_revision=1,
                kind="assumption",
                text="Publish pilot reports only",
                basis="Rollout plan",
                source_versions=[
                    SourceVersion(version_id=case.version.version_id, sha256=case.version.sha256)
                ],
                assumption=AssumptionDetails(
                    responsible="Owner",
                    verification_condition="Pilot confirmed",
                    consequences="Delay",
                    mitigation="Reserve a manual slot",
                ),
            ),
        )
    proposal: RefinementEvent = await case.service.execute(
        case.chat_id,
        PrepareRefinement(
            action="prepare",
            operation_id=uuid4(),
            expected_version=1,
            last_message_id=case.proposal.message_ids[-1],
        ),
    )
    event: RefinementEvent = await case.service.execute(
        case.chat_id,
        AcceptRefinement(
            action="accept",
            operation_id=uuid4(),
            expected_version=2,
            proposal_id=proposal.proposal_id,
        ),
    )
    assert event.receipt is not None
    return answer, DiscussionSelection(
        refinement_id=event.receipt.id,
        revision=1,
        run_id=run_id,
        requirement_id=requirement_id,
        decisions=(AddendumDecisionPin(decision_id=answer.decision_id, revision=1),),
    )


async def test_proposal_acceptance_waits_for_concurrent_assumption_verification(case: Case) -> None:
    answer: DecisionResult
    selection: DiscussionSelection
    answer, selection = await approved_with_assumption(case)
    basis: DiscussionBasis = await proposal_basis(case, case.chat_id, selection, lock=False)
    assert basis.decisions == (answer,)
    actor: ActorContext = case.resources.stores.actor
    assert actor.workspace_id is not None
    session: AsyncSession
    async with case.resources.stores.sessions() as session, session.begin():
        proposals: SqlAlchemyProposalStore = SqlAlchemyProposalStore(
            session, actor=actor, workspace_id=actor.workspace_id
        )
        pid: int | None = await session.scalar(text("SELECT pg_backend_pid()"))
        assert pid is not None

        async def locked_check() -> str:
            with pytest.raises(ArchitectureFailure) as failure:
                await proposals.discussion_basis(case.chat_id, selection, lock=True)
            return failure.value.code

        store: SqlAlchemyClarificationStore
        async with (
            asyncio.timeout(10),
            asyncio.TaskGroup() as group,
            case.resources.clarifications.open() as store,
        ):
            await store.resolve(
                answer.decision_id,
                ResolveAssumption(
                    operation_id=uuid4(),
                    expected_revision=1,
                    resolution="confirm",
                    reason="Owner verified pilot scope",
                ),
            )
            check: asyncio.Task[str] = group.create_task(locked_check())
            await wait_for_database_lock(case.resources.clarifications, pid)
        assert check.result() == "proposal_verification_changed"
    assert basis.decisions[0].resolution == "pending"


async def with_addendum_decision(case: Case) -> tuple[DecisionResult, DiscussionSelection]:
    run_id: UUID
    _requirement_id: UUID
    run_id, _requirement_id = await seed_analysis(case.resources, case.version, "Every day")
    state: ClarificationView = await case.service.clarifications.get(run_id)
    answer: DecisionResult = state.decisions[0]
    command: SaveBrdAddendum = await case.save_command()
    command.decisions = [AddendumDecisionPin(decision_id=answer.decision_id, revision=1)]
    saved: BrdAddendumView = await case.addendums.save(case.version.version_id, command)
    return answer, DiscussionSelection(
        run_id=case.proposal.basis.analysis.run_id,
        requirement_id=case.proposal.basis.requirement_id,
        refinement_id=command.refinements[0].refinement_id,
        revision=1,
        addendum_id=saved.id,
        addendum_sha256=saved.sha256,
    )


async def revise_in_shared_history(case: Case, answer: DecisionResult) -> None:
    original: ClarificationView = await case.service.clarifications.get(answer.run_id)
    version: DocumentVersionView = await upload(case.resources)
    document: ParsedDocument = await case.resources.documents.get_parsed_document(
        version.version_id
    )
    requirement: RequirementView = referenced_requirement(document, document.fragments[0])
    run_id: UUID = await reuse_analysis_history(
        case.resources.clarifications, document, requirement, history_id=original.history_id
    )
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key=original.questions[0].gap_key,
        text="Which schedule applies to the new contract?",
        basis="Separate reporting contract",
        dependent_decision="Schedule",
        blocking=True,
        requirement_ids=[requirement.id],
        sources=requirement.sources,
    )
    store: SqlAlchemyClarificationStore
    async with case.resources.clarifications.open() as store:
        await store.save_questions(run_id, [question])
    revised: ClarificationView = await case.service.clarifications.get(run_id)
    assert revised.questions[0].id == answer.question_id
    assert revised.questions[0].revision == answer.question_revision + 1
    assert await case.service.clarifications.get(answer.run_id) == original


@pytest.mark.parametrize("via_addendum", [False, True])
async def test_shared_question_identity_supersedes_unchanged_analysis_link(
    case: Case, via_addendum: bool
) -> None:
    answer: DecisionResult
    selection: DiscussionSelection
    if via_addendum:
        answer, selection = await with_addendum_decision(case)
    else:
        answer, selection = await approved_with_assumption(case)
    before: DiscussionBasis = await proposal_basis(case, case.chat_id, selection, lock=True)
    assert before.selection == selection

    await revise_in_shared_history(case, answer)
    for lock in (False, True):
        with pytest.raises(ArchitectureFailure) as failure:
            await proposal_basis(case, case.chat_id, selection, lock=lock)
        assert failure.value.code == "proposal_decision_changed"
