import asyncio
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from backend.test_helpers.architecture_resources import publication_resources
from solution_architect_ai.application.models.architecture_dto import DraftView, ImportDraft
from solution_architect_ai.application.models.extraction_models import ExtractionView
from solution_architect_ai.application.models.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.models import (
    ProjectRow,
    TaskRow,
    WorkspaceRepositoryRow,
    WorkspaceRow,
)
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_bound_services_keep_task_identity_after_another_task_is_resolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        second: TaskBinding = await resources.factory.task_service.prepare(
            resources.binding.project_id,
            CreateTask(operation_id=uuid4(), title="Independent bound service"),
        )
        services: tuple[ArchitectureService, ArchitectureService] = (
            resources.drafts,
            await resources.factory.for_task(second.task_id, write=True),
        )
        service: ArchitectureService
        name: str
        for service, name in zip(services, ("First draft", "Second draft"), strict=True):
            await service.import_draft(
                ImportDraft(
                    expected_version=0,
                    model_json=service.codec.encode(
                        ArchitectureModel(resources.scope.workspace_id, name)
                    ),
                )
            )
        drafts: list[DraftView] = list(await asyncio.gather(*(item.get() for item in services)))
        assert [
            (draft.task_id, draft.version, draft.model.name if draft.model else None)
            for draft in drafts
        ] == [
            (resources.binding.task_id, 1, "First draft"),
            (second.task_id, 1, "Second draft"),
        ]


async def test_parallel_http_requests_keep_draft_contexts_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        second: TaskBinding = await resources.factory.task_service.prepare(
            resources.binding.project_id,
            CreateTask(operation_id=uuid4(), title="Parallel HTTP task"),
        )
        task_ids: tuple[UUID, UUID] = (resources.binding.task_id, second.task_id)

        async def save_and_read(task_id: UUID, name: str, version: int) -> DraftView:
            url: str = f"/api/tasks/{task_id}/architecture-draft"
            saved: httpx.Response = await client.put(
                url,
                json={
                    "expected_version": version,
                    "model_json": resources.drafts.codec.encode(
                        ArchitectureModel(resources.scope.workspace_id, name)
                    ),
                },
            )
            assert saved.status_code == 200, saved.text
            read: httpx.Response = await client.get(url)
            assert read.status_code == 200, read.text
            return DraftView.model_validate_json(read.content)

        version: int
        for version in range(3):
            drafts: list[DraftView] = list(
                await asyncio.gather(
                    save_and_read(task_ids[0], f"Task alpha revision {version + 1}", version),
                    save_and_read(task_ids[1], f"Task beta revision {version + 1}", version),
                )
            )
            assert [
                (draft.task_id, draft.version, draft.model.name if draft.model else None)
                for draft in drafts
            ] == [
                (task_ids[0], version + 1, f"Task alpha revision {version + 1}"),
                (task_ids[1], version + 1, f"Task beta revision {version + 1}"),
            ]
        assert (
            await client.get(f"/api/tasks/{task_ids[0]}/architecture-draft/revisions/1")
        ).json()["model"]["name"] == "Task alpha revision 1"
        assert (
            await client.get(f"/api/tasks/{task_ids[1]}/architecture-draft/revisions/1")
        ).json()["model"]["name"] == "Task beta revision 1"


@pytest.mark.parametrize("restriction", ["read_only", "reconciliation"])
async def test_restricted_requests_can_read_analysis_but_cannot_write(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    restriction: str,
) -> None:
    extraction: ExtractionView = (await complete_reporting_analysis(analysis_client))[1]
    url: str = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": 0,
        "run_id": str(extraction.id),
        "expected_cycle": 0,
        "expected_resume_version": 0,
    }
    imported: httpx.Response = await analysis_client.post(f"{url}/import-analysis", json=command)
    assert imported.status_code == 200, imported.text
    if restriction == "read_only":
        monkeypatch.setenv("SAA_LOCAL_ACTOR__CAN_WRITE", "false")
    else:
        session: AsyncSession
        async with analysis_sessions.begin() as session:
            await session.execute(
                update(TaskRow)
                .where(TaskRow.id == DEFAULT_TASK_ID)
                .values(git_state="reconciliation_required")
            )
    restricted: FastAPI = create_app()
    async with (
        restricted.router.lifespan_context(restricted),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restricted), base_url="http://test"
        ) as client,
    ):
        suffix: str
        for suffix in ("", "/last-valid", "/revisions/1"):
            read: httpx.Response = await client.get(f"{url}{suffix}")
            assert read.status_code == 200, read.text
            assert read.json() == imported.json()
        artifact: str
        for artifact in ("A-01", "A-06", "A-07"):
            read = await client.get(
                f"/api/tasks/{DEFAULT_TASK_ID}/architecture/analyses/{extraction.id}"
                f"/artifacts/{artifact}"
            )
            assert read.status_code == 200, read.text
            assert read.json()["artifact"] == artifact
            assert read.json()["revision"]["task_id"] == str(DEFAULT_TASK_ID)
        assert (await client.get(f"{url}/views/{uuid4()}")).status_code == 404
        response: httpx.Response
        for response in (
            await client.put(url, json={"expected_version": 1, "model_json": "{}"}),
            await client.post(
                f"{url}/commands",
                json={
                    "expected_version": 1,
                    "commands": [{"kind": "rename_object", "object_id": str(uuid4()), "name": "X"}],
                },
            ),
            await client.post(f"{url}/import-analysis", json=command),
        ):
            assert response.status_code == (403 if restriction == "read_only" else 409)
            assert response.json()["code"] == (
                "permission_denied" if restriction == "read_only" else "reconciliation_required"
            )
        assert (await client.get(url)).json() == imported.json()
        for response in (
            await client.put(url, json={}),
            await client.post(f"{url}/commands", json={}),
            await client.post(f"{url}/import-analysis", json={}),
        ):
            assert response.status_code == 422, response.text
            assert response.json()["detail"][0]["loc"][0] == "body"


@pytest.mark.parametrize(("task_id", "status"), [("not-a-uuid", 422), (str(UUID(int=999)), 404)])
async def test_all_dependencies_validate_task_identity(
    analysis_client: httpx.AsyncClient, task_id: str, status: int
) -> None:
    url: str = f"/api/tasks/{task_id}/architecture-draft"
    responses: list[httpx.Response] = [
        await analysis_client.get(url),
        await analysis_client.get(f"{url}/last-valid"),
        await analysis_client.get(f"{url}/revisions/1"),
        await analysis_client.get(f"{url}/views/{uuid4()}"),
        await analysis_client.put(url, json={"expected_version": 0, "model_json": "{}"}),
        await analysis_client.post(
            f"{url}/commands",
            json={
                "expected_version": 1,
                "commands": [{"kind": "rename_object", "object_id": str(uuid4()), "name": "X"}],
            },
        ),
        await analysis_client.post(
            f"{url}/import-analysis",
            json={
                "operation_id": str(uuid4()),
                "expected_version": 0,
                "run_id": str(uuid4()),
                "expected_cycle": 0,
                "expected_resume_version": 0,
            },
        ),
        await analysis_client.get(
            f"/api/tasks/{task_id}/architecture/analyses/{uuid4()}/artifacts/A-01"
        ),
    ]
    response: httpx.Response
    for response in responses:
        assert response.status_code == status, response.text
        if status == 404:
            assert response.json() == {"code": "not_found"}
        else:
            assert response.json()["detail"][0]["loc"] == ["path", "task_id"]


@pytest.mark.parametrize(
    ("method", "suffix", "field"),
    [
        ("PUT", "/architecture-draft", "body"),
        ("POST", "/architecture-draft/commands", "body"),
        ("POST", "/architecture-draft/import-analysis", "body"),
        ("GET", "/architecture-draft/revisions/not-an-int", "path"),
        ("GET", "/architecture-draft/views/not-a-uuid", "path"),
        ("GET", "/architecture/analyses/not-a-uuid/artifacts/A-01", "path"),
        (
            "GET",
            "/architecture/analyses/10000000-0000-4000-8000-000000000099/artifacts/A-99",
            "path",
        ),
        (
            "GET",
            "/architecture-draft/views/10000000-0000-4000-8000-000000000099?version=0",
            "query",
        ),
        (
            "GET",
            "/architecture/analyses/10000000-0000-4000-8000-000000000099/artifacts/A-01?cycle=-1",
            "query",
        ),
    ],
)
async def test_invalid_operation_input_is_reported_before_missing_task(
    analysis_client: httpx.AsyncClient, method: str, suffix: str, field: str
) -> None:
    response: httpx.Response = await analysis_client.request(
        method, f"/api/tasks/{uuid4()}{suffix}", json={} if method != "GET" else None
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["loc"][0] == field


@pytest.mark.parametrize("mismatch", ["workspace", "repository"])
async def test_dependencies_reject_tasks_outside_server_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mismatch: str
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        foreign_workspace: UUID = uuid4()
        foreign_repository: UUID = uuid4()
        foreign_project: UUID = uuid4()
        foreign_task: UUID = uuid4()
        session: AsyncSession
        async with resources.sessions.begin() as session:
            session.add(WorkspaceRow(id=foreign_workspace, title="Foreign Workspace"))
            await session.flush()
            session.add(
                WorkspaceRepositoryRow(
                    workspace_id=foreign_workspace, repository_id=foreign_repository
                )
            )
            await session.flush()
            session.add(
                ProjectRow(
                    id=foreign_project, title="Foreign project", workspace_id=foreign_workspace
                )
            )
            await session.flush()
            session.add(
                TaskRow(
                    id=foreign_task,
                    project_id=(
                        foreign_project if mismatch == "workspace" else resources.binding.project_id
                    ),
                    repository_id=foreign_repository,
                    title="Inaccessible task",
                )
            )
        url: str = f"/api/tasks/{foreign_task}"
        responses: list[httpx.Response] = [
            await client.get(f"{url}/architecture-draft"),
            await client.put(
                f"{url}/architecture-draft", json={"expected_version": 0, "model_json": "{}"}
            ),
            await client.get(f"{url}/architecture/analyses/{uuid4()}/artifacts/A-01"),
            await client.post(
                f"{url}/architecture-draft/import-analysis",
                json={
                    "operation_id": str(uuid4()),
                    "expected_version": 0,
                    "run_id": str(uuid4()),
                    "expected_cycle": 0,
                    "expected_resume_version": 0,
                },
            ),
        ]
        response: httpx.Response
        for response in responses:
            assert response.status_code == 404, response.text
            assert response.json() == {"code": "not_found"}
