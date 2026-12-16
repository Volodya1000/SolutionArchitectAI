"""Approved R-01 discussion and BRD addendum for a real imported reporting model."""

import asyncio
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import BaseModel

from solution_architect_ai.application.internal.agents.requirement_refinement_agent import (
    RequirementRefinementAgent,
)
from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementInput,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumRefinementPin,
    BrdAddendumView,
    PrepareBrdAddendum,
    PreparedBrdAddendum,
    SaveBrdAddendum,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView, RunView, StartRun
from solution_architect_ai.application.models.inbound.discussion_models import (
    CreateDiscussion,
    RequirementSubject,
)
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    AcceptRefinement,
    PrepareRefinement,
    RefinementContent,
    RefinementEvent,
    RequirementRefinement,
)
from tools.design_demo import TASK_ROOT, request
from tools.design_demo_model import fact_requirement


async def post[T: BaseModel](
    client: httpx.AsyncClient, url: str, command: BaseModel, result: type[T]
) -> T:
    response: httpx.Response = await request(client, "POST", url, command.model_dump(mode="json"))
    return result.model_validate_json(response.content)


async def discuss_requirement(client: httpx.AsyncClient, draft: DraftView, text: str) -> RunView:
    assert draft.model is not None
    assert draft.model.analysis is not None
    discussion: CreateDiscussion = CreateDiscussion(
        operation_id=uuid4(),
        subject=RequirementSubject(
            kind="requirement",
            run_id=draft.model.analysis.run_id,
            requirement_id=fact_requirement(draft.model, "R-01").id,
        ),
    )
    chat: ChatView = await post(client, f"{TASK_ROOT}/discussions", discussion, ChatView)
    command: StartRun = StartRun(command_id=uuid4(), content=text)
    run: RunView = await post(client, f"{TASK_ROOT}/chats/{chat.id}/runs", command, RunView)
    async with asyncio.timeout(10):
        while not run.status.terminal:
            await asyncio.sleep(0.02)
            run = RunView.model_validate_json(
                (await request(client, "GET", f"{TASK_ROOT}/runs/{run.id}")).content
            )
    assert run.status == "completed", run.error_code
    return run


@dataclass(frozen=True)
class PreparedApproval:
    url: str
    command: AcceptRefinement

    async def approve(self, client: httpx.AsyncClient) -> RequirementRefinement:
        approved: RefinementEvent = await post(client, self.url, self.command, RefinementEvent)
        assert approved.receipt is not None
        return approved.receipt


async def prepare_approval(
    client: httpx.AsyncClient,
    draft: DraftView,
    monkeypatch: pytest.MonkeyPatch,
    scope: str,
) -> PreparedApproval:
    text: str = f"{scope}. Keep the one-minute ingestion deadline during normal business hours."
    run: RunView = await discuss_requirement(client, draft, text)

    async def generate(
        _self: RequirementRefinementAgent, context: RefinementInput
    ) -> RefinementContent:
        assert context.messages[-2].content == text
        return RefinementContent(
            text=text,
            reason="Confirm the limited rollout.",
            scope=scope,
            conditions="Keep the R-06 exception for outages.",
            divergence="Narrow the rollout.",
            open_remainder="Other stores are still under review.",
        )

    url: str = f"{TASK_ROOT}/chats/{run.chat_id}/requirement-refinement"
    prepare: PrepareRefinement = PrepareRefinement(
        action="prepare",
        operation_id=uuid4(),
        expected_version=0,
        last_message_id=run.assistant_message_id,
    )
    with monkeypatch.context() as patch:
        patch.setattr(RequirementRefinementAgent, "prepare", generate)
        proposed: RefinementEvent = await post(client, url, prepare, RefinementEvent)
    accept: AcceptRefinement = AcceptRefinement(
        action="accept",
        operation_id=uuid4(),
        expected_version=proposed.version,
        proposal_id=proposed.proposal_id,
    )
    return PreparedApproval(url, accept)


async def approve_refinement(
    client: httpx.AsyncClient, draft: DraftView, monkeypatch: pytest.MonkeyPatch
) -> RequirementRefinement:
    approval: PreparedApproval = await prepare_approval(
        client, draft, monkeypatch, "Pilot stores only"
    )
    return await approval.approve(client)


async def save_addendum(
    client: httpx.AsyncClient, refinement: RequirementRefinement
) -> BrdAddendumView:
    version_id: UUID | None = refinement.basis.sources[0].version_id
    assert version_id is not None
    root: str = f"{TASK_ROOT}/document-versions/{version_id}"
    selection: PrepareBrdAddendum = PrepareBrdAddendum(
        decisions=[],
        refinements=[
            AddendumRefinementPin(refinement_id=refinement.id, revision=refinement.revision)
        ],
    )
    prepared: PreparedBrdAddendum = await post(
        client, f"{root}/addendum-prepare", selection, PreparedBrdAddendum
    )
    save: SaveBrdAddendum = SaveBrdAddendum(
        operation_id=uuid4(),
        decisions=[],
        refinements=selection.refinements,
        text=prepared.text,
    )
    return await post(client, f"{root}/addendums", save, BrdAddendumView)
