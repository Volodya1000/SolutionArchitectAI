import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposal_refinement import (
    PreparedApproval,
    approve_refinement,
    prepare_approval,
    save_addendum,
)
from backend.test_helpers.publication_faults import run_crashing_backend
from backend.test_helpers.transaction_barrier import TransactionBarrier
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.brd_addendum_models import BrdAddendumView
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalCommand,
    ProposalRequirement,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationView,
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementAction,
    RefinementEvent,
    RefinementReview,
    RequirementRefinement,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import Decision
from solution_architect_ai.persistence.discussions.requirement_refinements import (
    SqlRequirementRefinementStore,
)
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from tools.design_demo import TASK_ROOT, current_draft, import_analysis, install_catalogue, request
from tools.design_demo_model import demo_id

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def prepare_command(
    client: httpx.AsyncClient, refinement: RequirementRefinement, addendum: BrdAddendumView
) -> StartProposal:
    url: str = f"{TASK_ROOT}/chats/{refinement.chat_id}/proposal-choices"
    choices: ProposalChoices = ProposalChoices.model_validate_json(
        (await request(client, "GET", url)).content
    )
    requirement: ProposalRequirement = next(
        item for item in choices.requirements if item.code == "R-01"
    )
    return StartProposal(
        operation_id=uuid4(),
        request_text="Assign daily sales ingestion for pilot stores.",
        expected_version=choices.base_version,
        expected_digest=choices.base_digest,
        expected_base_head=choices.base_head,
        expected_observed_head=choices.observed_head,
        requirement_id=requirement.id,
        requirement_revision=requirement.revision,
        view_id=choices.views[0].id,
        confirm_evidence=True,
        discussion=DiscussionSelection(
            refinement_id=refinement.id,
            revision=refinement.revision,
            run_id=refinement.basis.analysis.run_id,
            requirement_id=refinement.basis.requirement_id,
            addendum_id=addendum.id,
            addendum_sha256=addendum.sha256,
        ),
    )


async def read_card(client: httpx.AsyncClient, proposal_id: UUID) -> ProposalView:
    response: httpx.Response = await request(client, "GET", f"{TASK_ROOT}/proposals/{proposal_id}")
    return ProposalView.model_validate_json(response.content)


async def submit(client: httpx.AsyncClient, chat_id: UUID, command: StartProposal) -> ProposalView:
    response: httpx.Response = await client.post(
        f"{TASK_ROOT}/chats/{chat_id}/proposals", json=command.model_dump(mode="json")
    )
    assert response.status_code == 202, response.text
    proposal_id: UUID = UUID(response.json()["proposal_id"])
    async with asyncio.timeout(10):
        view: ProposalView = await read_card(client, proposal_id)
        while view.status == "running":
            await asyncio.sleep(0.02)
            view = await read_card(client, proposal_id)
    assert view.status == "ready", view.diagnostics
    assert view.diff
    return view


def decide(view: ProposalView, reason: str | None = None) -> ProposalCommand:
    return ProposalCommand(
        operation_id=uuid4(),
        expected_version=view.base_version,
        expected_review_digest=view.review_digest,
        reason=reason,
    )


@dataclass(frozen=True)
class DiscussionCase:
    client: httpx.AsyncClient
    resources: PublicationResources
    draft: DraftView
    start: StartProposal
    ready: ProposalView

    @property
    def accept_url(self) -> str:
        return f"{TASK_ROOT}/proposals/{self.ready.proposal_id}/accept"

    async def head(self) -> str:
        return await self.resources.repository.read_head(
            self.resources.scope, self.resources.binding.ready_git.branch_ref
        )


@asynccontextmanager
async def discussion_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[DiscussionCase]:
    monkeypatch.setenv("SAA_LLM__MODEL", "fake-chat")
    monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
    monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "4096")
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        draft: DraftView = await install_catalogue(client, await import_analysis(client, 15))
        refinement: RequirementRefinement = await approve_refinement(client, draft, monkeypatch)
        addendum: BrdAddendumView = await save_addendum(client, refinement)
        command: StartProposal = await prepare_command(client, refinement, addendum)
        ready: ProposalView = await submit(client, refinement.chat_id, command)
        assert ready.chat_id == refinement.chat_id
        assert ready.discussion is not None
        assert ready.discussion.selection == command.discussion
        assert ready.discussion.refinement == refinement
        assert ready.discussion.addendum == addendum
        yield DiscussionCase(client, resources, draft, command, ready)


def verify_assignment(case: DiscussionCase, saved: DraftView) -> None:
    assert case.draft.model is not None
    assert case.ready.discussion is not None
    assert saved.model is not None
    assert saved.model.requirements == case.draft.model.requirements
    assert saved.model.analysis == case.draft.model.analysis
    assert saved.model.relationships == case.draft.model.relationships
    assert sorted(node.object_id for node in saved.model.views[0].nodes) == sorted(
        [demo_id("system"), demo_id("query-service"), demo_id("sales-loader")]
    )
    assert len(saved.model.decisions) == len(case.draft.model.decisions) + 1
    assignment: Decision
    (assignment,) = [
        item for item in saved.model.decisions if item.id != demo_id("legacy-recovery-decision")
    ]
    assert assignment.status == "accepted"
    assert assignment.requirement_refs == (
        EntityRevision(case.start.requirement_id, case.start.requirement_revision),
    )
    assert assignment.subject_refs == (SubjectRef(SubjectKind.OBJECT, demo_id("sales-loader")),)
    refinement: RequirementRefinement = case.ready.discussion.refinement
    assert str(refinement.id) in assignment.proposal
    assert refinement.content.text in assignment.proposal
    assert refinement.content.conditions in assignment.proposal
    assert refinement.content.open_remainder in assignment.proposal


async def interrupt_publication(
    case: DiscussionCase, saved: DraftView, before: str, tmp_path: Path
) -> tuple[PublishDraft, str]:
    publish: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=saved.version,
        expected_head=before,
        reason="Publish the approved pilot design separately.",
    )
    await run_crashing_backend(case.resources, publish, "after_ref_cas", tmp_path)
    head: str = await case.head()
    assert head != before
    revision: Revision = await case.resources.repository.read_revision(case.resources.scope, head)
    assert revision.parent_shas == (before,)
    assert saved.model is not None
    assert revision.model.decisions == saved.model.decisions
    pending: OperationView = await case.resources.service.get_operation(publish.operation_id)
    assert pending.outcome == "pending"
    assert pending.planned_sha == head
    assert await case.resources.drafts.get() == saved
    return publish, head


async def test_discussion_acceptance_and_publication_recover_separate_receipts_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with discussion_case(tmp_path, monkeypatch) as case:
        command: ProposalCommand = decide(case.ready)
        before: str = await case.head()
        response: httpx.Response = await case.client.post(
            case.accept_url, json=command.model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        assert await case.head() == before
        saved: DraftView = await case.resources.drafts.get()
        assert saved.version == case.draft.version + 1
        verify_assignment(case, saved)

        publish: PublishDraft
        head: str
        publish, head = await interrupt_publication(case, saved, before, tmp_path)

    # Retry with the original command, independently of the publication outcome.
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        replay: httpx.Response = await client.post(
            case.accept_url, json=command.model_dump(mode="json")
        )
        assert replay.status_code == 200, replay.text
        assert replay.json() == response.json()
        accepted: ProposalView = await read_card(client, case.ready.proposal_id)
        assert accepted == ProposalView.model_validate_json(replay.content)
        assert accepted.status == "accepted"
        assert accepted.discussion == case.ready.discussion
        assert accepted.accepted_version == saved.version
        assert accepted.accepted_digest == case.ready.candidate_digest
        assert await current_draft(client) == saved
        await verify_history(client, accepted)
        await verify_publication(client, publish, head)
        assert await read_card(client, case.ready.proposal_id) == accepted
        changed: httpx.Response = await client.post(
            case.accept_url, json={**command.model_dump(mode="json"), "reason": "A new reason"}
        )
        assert changed.status_code == 409
        assert changed.json()["code"] == "proposal_operation_conflict"
        assert await current_draft(client) == saved


async def verify_history(client: httpx.AsyncClient, accepted: ProposalView) -> None:
    assert accepted.discussion is not None
    assert accepted.discussion.addendum is not None
    root: str = f"{TASK_ROOT}/chats/{accepted.chat_id}"
    assert (await request(client, "GET", f"{root}/proposals")).json() == [str(accepted.message_id)]
    history: RefinementReview = RefinementReview.model_validate_json(
        (await request(client, "GET", f"{root}/requirement-refinement")).content
    )
    assert [event.receipt for event in history.history if event.receipt] == [
        accepted.discussion.refinement
    ]
    addendum: BrdAddendumView = accepted.discussion.addendum
    url: str = f"{TASK_ROOT}/document-versions/{addendum.source_version_id}/addendums"
    assert (await request(client, "GET", url)).json() == [addendum.model_dump(mode="json")]


async def verify_publication(client: httpx.AsyncClient, publish: PublishDraft, head: str) -> None:
    root: str = f"{TASK_ROOT}/architecture"
    response: httpx.Response = await client.post(
        f"{root}/publications", json=publish.model_dump(mode="json")
    )
    assert response.status_code == 200, response.text
    operation: OperationView = OperationView.model_validate_json(
        (await request(client, "GET", f"{root}/operations/{publish.operation_id}")).content
    )
    assert operation.outcome == "succeeded"
    assert isinstance(operation.result, PublicationResult)
    assert operation.result == PublicationResult.model_validate_json(response.content)
    assert operation.result.operation_id == publish.operation_id
    assert operation.result.draft_version == publish.draft_version
    assert operation.result.commit_sha == head
    status: httpx.Response = await request(client, "GET", root)
    assert status.json()["observed_head"] == operation.result.commit_sha
    assert status.json()["published_draft_version"] == publish.draft_version


async def revise(case: DiscussionCase, parent: ProposalView, feedback: str) -> ProposalView:
    revision: StartProposal = StartProposal.model_validate(
        {
            **case.start.model_dump(),
            "operation_id": uuid4(),
            "parent_proposal_id": parent.proposal_id,
            "feedback": feedback,
        }
    )
    child: ProposalView = await submit(case.client, parent.chat_id, revision)
    assert child.parent_proposal_id == parent.proposal_id
    assert child.discussion == parent.discussion
    return child


async def test_revision_and_rejection_preserve_discussion_without_changing_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with discussion_case(tmp_path, monkeypatch) as case:
        url: str = f"{TASK_ROOT}/chats/{case.ready.chat_id}/proposals"
        replay: httpx.Response = await case.client.post(
            url, json=case.start.model_dump(mode="json")
        )
        assert replay.status_code == 202, replay.text
        assert replay.json()["proposal_id"] == str(case.ready.proposal_id)
        changed: httpx.Response = await case.client.post(
            url, json=case.start.model_dump(mode="json", exclude={"discussion"})
        )
        assert changed.status_code == 409, changed.text
        assert changed.json()["code"] == "proposal_operation_conflict"
        child: ProposalView = await revise(
            case, case.ready, "Compare a separate worker during outages."
        )
        rejection: ProposalCommand = decide(child, "Defer the change until pilot approval.")
        rejected: httpx.Response = await case.client.post(
            f"{TASK_ROOT}/proposals/{child.proposal_id}/reject",
            json=rejection.model_dump(mode="json"),
        )
        assert rejected.status_code == 200, rejected.text
        parent: ProposalView = await read_card(case.client, case.ready.proposal_id)
        final: ProposalView = await read_card(case.client, child.proposal_id)
        assert parent.status == "superseded"
        assert parent.discussion == final.discussion == child.discussion
        assert final.status == "rejected"
        assert final.reason == rejection.reason
        assert final.actions == ("revise",)
        follow_up: ProposalView = await revise(
            case, final, "Propose an alternative for pilot stores."
        )
        assert await read_card(case.client, child.proposal_id) == final
        assert sorted((await request(case.client, "GET", url)).json()) == sorted(
            [str(parent.message_id), str(final.message_id), str(follow_up.message_id)]
        )
        assert await case.resources.drafts.get() == case.draft
        assert await case.head() == case.ready.observed_head


async def race_refinement(
    case: DiscussionCase,
    command: ProposalCommand,
    approval: PreparedApproval,
    monkeypatch: pytest.MonkeyPatch,
) -> httpx.Response:
    barrier: TransactionBarrier = TransactionBarrier()
    append: Callable[
        [SqlRequirementRefinementStore, UUID, RefinementAction, RefinementEvent], Awaitable[None]
    ] = SqlRequirementRefinementStore.append

    async def hold_new_revision(
        store: SqlRequirementRefinementStore,
        chat_id: UUID,
        action: RefinementAction,
        event: RefinementEvent,
    ) -> None:
        await append(store, chat_id, action, event)
        if event.receipt is not None:
            await barrier.hold(store.session)

    monkeypatch.setattr(SqlRequirementRefinementStore, "append", hold_new_revision)
    refinement: RequirementRefinement | BaseException
    acceptance: httpx.Response | BaseException
    refinement, acceptance = await barrier.compete(
        case.resources.sessions,
        approval.approve(case.client),
        lambda: case.client.post(case.accept_url, json=command.model_dump(mode="json")),
    )
    assert isinstance(refinement, RequirementRefinement), refinement
    assert refinement.revision == 2
    assert isinstance(acceptance, httpx.Response), acceptance
    return acceptance


def assert_stale(ready: ProposalView, stale: ProposalView) -> None:
    assert stale.status == "stale", stale.diagnostics
    assert "proposal_refinement_changed" in stale.diagnostics
    assert "accept" not in stale.actions
    assert stale.discussion == ready.discussion
    assert stale.diff == ready.diff
    assert stale.accepted_version is None


@pytest.mark.parametrize("concurrent", [False, True])
async def test_new_refinement_blocks_old_card_even_when_committed_during_accept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, concurrent: bool
) -> None:
    async with discussion_case(tmp_path, monkeypatch) as case:
        command: ProposalCommand = decide(case.ready)
        approval: PreparedApproval = await prepare_approval(
            case.client, case.draft, monkeypatch, "One store only"
        )
        response: httpx.Response
        if concurrent:
            response = await race_refinement(case, command, approval, monkeypatch)
        else:
            changed: RequirementRefinement = await approval.approve(case.client)
            assert changed.revision == 2
            assert_stale(case.ready, await read_card(case.client, case.ready.proposal_id))
            response = await case.client.post(case.accept_url, json=command.model_dump(mode="json"))
        assert response.status_code == 200, response.text
        stale: ProposalView = ProposalView.model_validate_json(response.content)
        assert_stale(case.ready, stale)
        replay: httpx.Response = await case.client.post(
            case.accept_url, json=command.model_dump(mode="json")
        )
        assert replay.status_code == 200
        assert replay.json() == response.json()
        assert await read_card(case.client, case.ready.proposal_id) == stale
        assert await case.resources.drafts.get() == case.draft
        assert await case.head() == case.ready.observed_head


class BasisReader(Protocol):
    async def __call__(
        self,
        store: SqlAlchemyProposalStore,
        chat_id: UUID,
        selection: DiscussionSelection,
        /,
        *,
        lock: bool = False,
    ) -> DiscussionBasis: ...


async def test_addendum_lost_while_accept_waited_for_writer_cannot_produce_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with discussion_case(tmp_path, monkeypatch) as case:
        assert case.ready.discussion is not None
        addendum: BrdAddendumView | None = case.ready.discussion.addendum
        assert addendum is not None
        path: Path = tmp_path / "files" / addendum.storage_key
        assert await asyncio.to_thread(path.read_text) == addendum.text
        original: BasisReader = SqlAlchemyProposalStore.discussion_basis

        async def remove_after_check(
            store: SqlAlchemyProposalStore,
            chat_id: UUID,
            selection: DiscussionSelection,
            *,
            lock: bool = False,
        ) -> DiscussionBasis:
            current: DiscussionBasis = await original(store, chat_id, selection, lock=lock)
            if lock:
                await asyncio.to_thread(path.unlink)
            return current

        monkeypatch.setattr(SqlAlchemyProposalStore, "discussion_basis", remove_after_check)
        response: httpx.Response = await case.client.post(
            case.accept_url, json=decide(case.ready).model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        stale: ProposalView = ProposalView.model_validate_json(response.content)
        assert stale.status == "stale"
        assert "proposal_addendum_changed" in stale.diagnostics
        assert stale.discussion == case.ready.discussion
        assert await case.resources.drafts.get() == case.draft
        assert await case.head() == case.ready.observed_head
