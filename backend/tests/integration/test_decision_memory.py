from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.acceptance_case import AcceptanceCase, acceptance_resources
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.context.discussion.decision_memory_context import (
    MemoryContext,
)
from solution_architect_ai.application.internal.context.discussion.discussion_context_builder import (
    DiscussionContextBuilder,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView, ImportDraft
from solution_architect_ai.application.models.inbound.decision_memory_models import (
    DecisionMemoryEntry,
    DecisionMemoryView,
)
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.decision_memory_service import DecisionMemoryService
from solution_architect_ai.application.services.task_conversation_services import (
    TaskConversationFactory,
    TaskConversationServices,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import Decision, DecisionStatus
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.persistence.models import TaskRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="acceptance_case")
async def acceptance_case_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[AcceptanceCase]:
    async with acceptance_resources(tmp_path, monkeypatch) as case:
        yield case


async def test_decision_memory_reads_exact_accepted_receipt_from_another_chat(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    assert (await case.accept(case.command())).accepted_version == 2
    root: str = f"/api/tasks/{case.record.view.task_id}"
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.get(root + "/decision-memory?version=1")
        assert response.status_code == 200
        assert response.json()["decisions"] == []
        response = await client.get(root + "/decision-memory?version=2")
        assert response.status_code == 200
        memory: DecisionMemoryView = DecisionMemoryView.model_validate(response.json())
        assert len(memory.decisions) == 1
        entry: DecisionMemoryEntry = memory.decisions[0]
        assert entry.origin is not None
        assert entry.origin.proposal_id == case.record.view.proposal_id
        assert entry.origin.message_id == case.record.view.message_id
        assert entry.origin.chat_id == case.record.view.chat_id
        assert entry.origin.request_text == case.record.view.request_text
        assert entry.sources == case.preflight.base.model.sources
        assert entry.applicable
        assert memory.accepted_grounds == (EntityRevision(entry.decision.id, 1),)
        chat: httpx.Response = await client.post(root + "/chats", json={"title": "Second chat"})
        assert chat.status_code == 201
        second_id: UUID = UUID(chat.json()["id"])
        response = await client.get(root + f"/chats/{entry.origin.chat_id}")
        assert response.status_code == 200
        assert [message["id"] for message in response.json()["messages"]] == [
            str(entry.origin.message_id)
        ]
        topic: httpx.Response = await client.post(
            root + "/discussions",
            json={
                "operation_id": str(uuid4()),
                "subject": {
                    "kind": "decision",
                    "decision_id": str(entry.decision.id),
                    "version": 2,
                },
            },
        )
        assert topic.status_code == 201
        topic_id: UUID = UUID(topic.json()["id"])
        assert topic.json()["title"] == "Loader: R-01"
        services: TaskConversationServices = await (
            await case.resources.app.state.dishka_container.get(TaskConversationFactory)
        ).for_task(case.record.view.task_id)
        builder: DiscussionContextBuilder = DiscussionContextBuilder(
            services.discussions,
            services.discussions.discussion_store_context,
            services.discussions.clarification_service,
            services.discussions.decision_memory,
        )
        context: PreparedDiscussion | None = await builder.prepare(second_id)
        assert context is not None
        assert (
            MemoryContext.model_validate_json(context.messages[-1].content).decisions[0].proposal
            == entry.decision.proposal
        )
        context = await builder.prepare(topic_id)
        assert context is not None
        assert MemoryContext.model_validate_json(context.messages[-1].content).version == 2
        response = await client.get(root + f"/decision-memory/{entry.decision.id}?version=2")
        assert response.status_code == 200
        assert response.json()["entry"] == entry.model_dump(mode="json")
        response = await client.get(root + f"/decision-memory/{entry.decision.id}?version=1")
        assert response.status_code == 404
        await case.resources.drafts.import_draft(
            ImportDraft(expected_version=2, model_json="{invalid json")
        )
        assert await builder.prepare(second_id) is None
        context = await builder.prepare(topic_id)
        assert context is not None
        assert MemoryContext.model_validate_json(context.messages[-1].content).version == 2


async def test_task_memory_retains_historical_basis_and_legacy_gaps_after_new_revision(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    await case.accept(case.command())
    memory_service: DecisionMemoryService = await case.resources.factory.memory_for_task(
        case.record.view.task_id
    )
    old: DecisionMemoryView = await memory_service.get(2)
    current: DraftView = await case.resources.drafts.get()
    assert current.model is not None
    original: Decision = current.model.decisions[0]
    legacy: Decision = replace(original, id=uuid4(), proposal="Old imported choice without receipt")
    hypothesis: Decision = replace(
        original,
        id=uuid4(),
        status=DecisionStatus.PROPOSED,
        proposal="Unconfirmed broker hypothesis",
    )
    requirement: Requirement = replace(
        current.model.requirements[0], revision=2, normalized_text="Load weekly."
    )
    await case.resources.save_model(
        replace(
            current.model,
            requirements=(requirement,),
            decisions=(original, legacy, hypothesis),
        ),
        2,
    )
    fresh: DecisionMemoryService = await case.resources.factory.memory_for_task(
        case.record.view.task_id
    )
    now: DecisionMemoryView = await fresh.get()
    assert now.version == 3
    assert now.accepted_grounds == ()
    assert len(now.decisions) == 3
    by_id: dict[UUID, DecisionMemoryEntry] = {entry.decision.id: entry for entry in now.decisions}
    assert by_id[original.id].origin == old.decisions[0].origin
    assert "accepted_dependencies_changed" in by_id[original.id].missing_links
    assert by_id[legacy.id].origin is None
    assert "original_message_unrecorded" in by_id[legacy.id].missing_links
    assert by_id[hypothesis.id].decision.status == DecisionStatus.PROPOSED
    assert not by_id[hypothesis.id].applicable
    assert await fresh.get(2) == old


async def test_decision_memory_never_borrows_another_tasks_acceptance_receipt(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    await case.accept(case.command())
    project_id: UUID
    session: AsyncSession
    other_task: UUID = uuid4()
    async with case.resources.sessions() as session, session.begin():
        original_task: TaskRow | None = await session.get(TaskRow, case.record.view.task_id)
        assert original_task is not None
        project_id = original_task.project_id
        session.add(
            TaskRow(
                id=other_task,
                project_id=project_id,
                title="Independent task",
                repository_id=original_task.repository_id,
            )
        )
    second: DecisionMemoryService = await case.resources.factory.memory_for_task(other_task)
    with pytest.raises(Missing, match="architecture_draft"):
        await second.get(2)
    original: DraftView = await case.resources.drafts.get()
    assert original.model is not None
    drafts: ArchitectureService = await case.resources.factory.for_task(other_task)
    await drafts.import_draft(
        ImportDraft(expected_version=0, model_json=drafts.codec.encode(original.model))
    )
    other: DecisionMemoryView = await second.get()
    assert len(other.decisions) == 1
    assert other.decisions[0].decision.id == original.model.decisions[0].id
    assert other.decisions[0].origin is None
    assert other.accepted_grounds == ()
    client: httpx.AsyncClient
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
    ) as client:
        foreign: httpx.Response = await client.get(f"/api/tasks/{uuid4()}/decision-memory")
        assert foreign.status_code == 404
        invalid: httpx.Response = await client.get(
            f"/api/tasks/{other_task}/decision-memory?version=0"
        )
        assert invalid.status_code == 422
