import asyncio
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter

from solution_architect_ai.application.models.inbound.chat_dto import ChatView, RunView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.task_models import (
    ProjectSummary,
    TaskBinding,
    TaskSummary,
)
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
BRD: Final[Path] = Path(__file__).parents[3] / "docs/examples/reporting-system.md"


async def create_task(client: httpx.AsyncClient, title: str) -> TaskBinding:
    projects: httpx.Response = await client.get("/api/projects")
    assert projects.status_code == 200, projects.text
    available: list[ProjectSummary] = TypeAdapter(list[ProjectSummary]).validate_json(
        projects.content
    )
    assert len(available) == 1
    # Provisioning remains an explicit setup operation, never a side effect of listing.
    app: FastAPI = create_app()
    async with app.state.dishka_container:
        workspace: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        await workspace.provision_project(available[0].project_id)
    refreshed: httpx.Response = await client.get("/api/projects")
    assert refreshed.json()[0]["can_create_tasks"] is True
    response: httpx.Response = await client.post(
        f"/api/projects/{available[0].project_id}/tasks",
        json={"operation_id": str(uuid4()), "title": title},
    )
    assert response.status_code == 201, response.text
    return TypeAdapter(TaskBinding).validate_json(response.content)


async def wait_analysis(client: httpx.AsyncClient, root: str, run_id: UUID) -> ExtractionView:
    async with asyncio.timeout(120):
        while True:
            response: httpx.Response = await client.get(f"{root}/extractions/{run_id}")
            assert response.status_code == 200, response.text
            view: ExtractionView = ExtractionView.model_validate_json(response.content)
            if view.status == RunStatus.WAITING_INPUT or view.status.terminal:
                assert view.status == RunStatus.WAITING_INPUT, view.model_dump_json()
                return view
            await asyncio.sleep(0.05)


async def create_two_tasks(client: httpx.AsyncClient) -> tuple[str, str]:
    a: TaskBinding = await create_task(client, "Scope A")
    b: TaskBinding = await create_task(client, "Scope B")
    await assert_task_titles(client, a, b)
    return f"/api/tasks/{a.task_id}", f"/api/tasks/{b.task_id}"


async def assert_task_titles(client: httpx.AsyncClient, a: TaskBinding, b: TaskBinding) -> None:
    listed: httpx.Response = await client.get(f"/api/projects/{a.project_id}/tasks")
    tasks: list[TaskSummary] = TypeAdapter(list[TaskSummary]).validate_json(listed.content)
    assert {(task.binding.task_id, task.title) for task in tasks} >= {
        (a.task_id, "Scope A"),
        (b.task_id, "Scope B"),
    }


async def upload_version(
    analysis_client: httpx.AsyncClient, root_a: str
) -> tuple[dict[str, str], DocumentVersionView]:
    upload_id: UUID = uuid4()
    params: dict[str, str] = {"operation_id": str(upload_id), "filename": "reporting.md"}
    uploaded: httpx.Response = await analysis_client.post(
        f"{root_a}/documents",
        params=params,
        content=BRD.read_bytes(),
        headers={"content-type": "text/markdown"},
    )
    assert uploaded.status_code == 201, uploaded.text
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    return params, version


async def start_analysis(
    analysis_client: httpx.AsyncClient, root_a: str, version: DocumentVersionView
) -> tuple[dict[str, object], ExtractionView, ClarificationView]:
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "version_ids": [str(version.version_id)],
    }
    started: httpx.Response = await analysis_client.post(f"{root_a}/extractions", json=command)
    assert started.status_code == 202, started.text
    run_id: UUID = ExtractionView.model_validate_json(started.content).id
    view: ExtractionView = await wait_analysis(analysis_client, root_a, run_id)
    state_response: httpx.Response = await analysis_client.get(
        f"{root_a}/extractions/{run_id}/clarifications"
    )
    state: ClarificationView = ClarificationView.model_validate_json(state_response.content)
    assert state.questions
    return command, view, state


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_archived_brd_keeps_analysis_and_replay_but_rejects_new_selection_and_foreign_restore(
    analysis_client: httpx.AsyncClient,
) -> None:
    root: str
    foreign: str
    root, foreign = await create_two_tasks(analysis_client)
    version: DocumentVersionView
    _, version = await upload_version(analysis_client, root)
    command: dict[str, object]
    run: ExtractionView
    command, run, _ = await start_analysis(analysis_client, root, version)
    source: str = f"/document-versions/{version.version_id}"
    before: httpx.Response = await analysis_client.get(f"{root}{source}/parsed")
    assert before.status_code == 200
    archive: str = f"/documents/{version.file_id}/archive"
    assert (await analysis_client.put(root + archive, json={"archived": True})).status_code == 200
    restore: httpx.Response = await analysis_client.put(foreign + archive, json={"archived": False})
    assert restore.status_code == 404
    assert (await analysis_client.get(f"{foreign}/documents?include_archived=true")).json() == []
    assert (await analysis_client.get(f"{foreign}{source}/content")).status_code == 404
    assert (await analysis_client.get(f"{root}{source}/content")).content == BRD.read_bytes()
    assert (await analysis_client.get(f"{root}{source}/parsed")).json() == before.json()
    replay: httpx.Response = await analysis_client.post(f"{root}/extractions", json=command)
    assert ExtractionView.model_validate_json(replay.content).requirements == run.requirements
    new: httpx.Response = await analysis_client.post(
        f"{root}/extractions", json={**command, "operation_id": str(uuid4())}
    )
    assert new.status_code == 409
    assert new.json()["code"] == "document_archived"
    assert (await analysis_client.put(root + archive, json={"archived": False})).status_code == 200
    assert (await analysis_client.get(f"{root}/documents")).json()[0]["file_id"] == str(
        version.file_id
    )


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_task_analysis_answer_discussion_and_foreign_ids_are_isolated(
    analysis_client: httpx.AsyncClient,
) -> None:
    root_a, root_b = await create_two_tasks(analysis_client)
    params, version = await upload_version(analysis_client, root_a)
    assert root_a == f"/api/tasks/{version.task_id}"
    command, view, state = await start_analysis(analysis_client, root_a, version)
    answer: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_question_revision": state.questions[0].revision,
        "kind": "answer",
        "text": "Один час",
        "basis": "Решение архитектора A",
        "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
    }
    answer_path: str = f"/extractions/{view.id}/questions/{state.questions[0].id}/answers"
    answered: httpx.Response = await analysis_client.post(root_a + answer_path, json=answer)
    assert answered.status_code == 200, answered.text
    assert (await analysis_client.post(root_a + answer_path, json=answer)).json() == answered.json()
    discussion: dict[str, object] = {
        "operation_id": str(uuid4()),
        "subject": {
            "kind": "requirement",
            "run_id": str(view.id),
            "requirement_id": str(view.requirements[0].id),
        },
    }
    created: httpx.Response = await analysis_client.post(f"{root_a}/discussions", json=discussion)
    assert created.status_code == 201, created.text
    chat: ChatView = ChatView.model_validate_json(created.content)
    assert root_a == f"/api/tasks/{chat.task_id}"
    assert (await analysis_client.get(f"{root_b}/chats")).json() == []
    assert (await analysis_client.get(f"{root_b}/documents")).json() == []
    assert (await analysis_client.get(f"{root_b}/extractions")).json() == []
    for suffix in [
        f"/document-versions/{version.version_id}/content",
        f"/extractions/{view.id}",
        f"/extractions/{view.id}/clarifications",
        f"/chats/{chat.id}/discussion",
        f"/clarification-operations/{answer['operation_id']}",
        f"/discussion-operations/{discussion['operation_id']}",
    ]:
        assert (await analysis_client.get(root_b + suffix)).status_code == 404
    assert (await analysis_client.post(root_b + answer_path, json=answer)).status_code == 404
    assert (await analysis_client.post(f"{root_b}/extractions", json=command)).status_code == 404
    assert (await analysis_client.post(f"{root_b}/discussions", json=discussion)).status_code == 404
    assert (
        await analysis_client.post(
            f"{root_b}/chats/{chat.id}/state",
            json={
                "operation_id": str(uuid4()),
                "state": "closed",
                "expected_revision": 0,
            },
        )
    ).status_code == 404
    assert (
        await analysis_client.post(
            f"{root_b}/documents",
            params=params,
            content=BRD.read_bytes(),
            headers={"content-type": "text/markdown"},
        )
    ).status_code == 409
    assert (await analysis_client.get(f"{root_b}/documents")).json() == []
    assert (
        await analysis_client.get(f"{root_a}/document-versions/{version.version_id}/content")
    ).content == BRD.read_bytes()
    assert (await analysis_client.get(f"{root_b}/overview")).json()["selected_analysis"] is None

    await assert_matching_scope(analysis_client, root_b, state, command)


async def assert_matching_scope(
    client: httpx.AsyncClient, root: str, state: ClarificationView, command: dict[str, object]
) -> None:
    foreign: httpx.Response = await client.get(
        f"{root}/extractions/matching",
        params={"version_ids": str(state.questions[0].sources[0].version_id), "analysis_scope": ""},
    )
    assert foreign.status_code == 404, foreign.text
    _, local = await upload_version(client, root)
    history: httpx.Response = await client.get(
        f"{root}/extractions/matching",
        params={
            "version_ids": str(local.version_id),
            "analysis_scope": "",
            "answer_history_id": str(state.history_id),
        },
    )
    assert history.status_code == 404, history.text
    replay: httpx.Response = await client.post(
        f"{root}/extractions",
        json={**command, "version_ids": [str(local.version_id)]},
    )
    assert replay.status_code == 409, replay.text
    assert (await client.get(f"{root}/extractions")).json() == []


async def test_scoped_chat_worker_sse_command_scope_and_legacy_compatibility(
    analysis_client: httpx.AsyncClient,
) -> None:
    task: TaskBinding = await create_task(analysis_client, "Background task")
    root: str = f"/api/tasks/{task.task_id}"
    response: httpx.Response = await analysis_client.post(
        f"{root}/chats", json={"title": "Scoped chat"}
    )
    chat: ChatView = ChatView.model_validate_json(response.content)
    command: dict[str, str] = {"command_id": str(uuid4()), "content": "Hello scoped worker"}
    started: httpx.Response = await analysis_client.post(
        f"{root}/chats/{chat.id}/runs", json=command
    )
    assert started.status_code == 202, started.text
    run: RunView = RunView.model_validate_json(started.content)
    async with asyncio.timeout(30):
        while not run.status.terminal:
            await asyncio.sleep(0.05)
            response = await analysis_client.get(f"{root}/runs/{run.id}")
            run = RunView.model_validate_json(response.content)
    assert run.status == RunStatus.COMPLETED
    assert run.content
    assert (await analysis_client.get(f"{root}/runs/{run.id}/events")).text.startswith("id:")
    assert (await analysis_client.get(f"/api/runs/{run.id}/events")).status_code == 404
    legacy: httpx.Response = await analysis_client.post("/api/chats", json={"title": "Legacy chat"})
    legacy_chat: ChatView = ChatView.model_validate_json(legacy.content)
    assert legacy_chat.task_id == DEFAULT_TASK_ID
    assert (await analysis_client.get(f"/api/chats/{legacy_chat.id}")).status_code == 200
    assert (
        await analysis_client.get(f"/api/tasks/{DEFAULT_TASK_ID}/chats/{legacy_chat.id}")
    ).status_code == 200
    assert (await analysis_client.get(f"{root}/chats/{legacy_chat.id}")).status_code == 404
    assert (
        await analysis_client.post(f"/api/chats/{legacy_chat.id}/runs", json=command)
    ).status_code == 409
    assert (await analysis_client.get(f"/api/chats/{legacy_chat.id}")).json()["messages"] == []
    assert (await analysis_client.get(f"/api/tasks/{uuid4()}/documents")).status_code == 404


async def test_readonly_actor_can_read_scope_but_cannot_create_chat_or_upload(
    analysis_client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await analysis_client.get("/api/projects")).status_code == 200
    monkeypatch.setenv("SAA_LOCAL_ACTOR__CAN_WRITE", "false")
    app: FastAPI = create_app()
    client: httpx.AsyncClient
    async with (
        app.state.dishka_container,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        projects: httpx.Response = await client.get("/api/projects")
        assert projects.json()[0]["can_create_tasks"] is False
        root: str = f"/api/tasks/{DEFAULT_TASK_ID}"
        assert (await client.get(f"{root}/documents")).json() == []
        assert (await client.post(f"{root}/chats", json={"title": "Denied"})).status_code == 403
        assert (
            await client.post(
                f"{root}/chats/{uuid4()}/state",
                json={
                    "operation_id": str(uuid4()),
                    "state": "closed",
                    "expected_revision": 0,
                },
            )
        ).status_code == 403
        assert (
            await client.post(
                f"{root}/documents",
                params={"operation_id": str(uuid4()), "filename": "denied.md"},
                content=b"Denied",
                headers={"content-type": "text/markdown"},
            )
        ).status_code == 403
        assert (await client.get(f"{root}/chats")).json() == []
        assert (await client.get(f"{root}/documents")).json() == []
