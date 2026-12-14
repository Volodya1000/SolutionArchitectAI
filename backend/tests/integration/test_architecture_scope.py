import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.database import database_url
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
PROJECT: Final[UUID] = UUID("10000000-0000-4000-8000-000000000001")
FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/pr4a/reporting-draft.json"


@pytest.fixture(name="client")
async def scope_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[httpx.AsyncClient]:
    database: str
    database = bootstrap().database.database
    monkeypatch.setenv("SAA_DATABASE__DATABASE", database)
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    app: FastAPI = create_app()
    client: httpx.AsyncClient
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        publications: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        await publications.provision_project(PROJECT)
        yield client


async def test_two_tasks_same_workspace_have_independent_drafts_and_no_actor_leak(
    client: httpx.AsyncClient,
) -> None:
    second: httpx.Response = await client.post(
        f"/api/projects/{PROJECT}/tasks", json={"title": "Second", "operation_id": str(uuid4())}
    )
    assert second.status_code == 201, second.text
    task_id: str = second.json()["task_id"]
    assert second.json()["git_state"] == "ready"
    assert second.json()["head_sha"] == second.json()["base_main_sha"]
    urls: tuple[str, str] = (
        f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft",
        f"/api/tasks/{task_id}/architecture-draft",
    )
    model: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    model["workspace_id"] = str(WORKSPACE)
    responses: list[httpx.Response] = list(
        await asyncio.gather(
            *(
                client.put(url, json={"expected_version": 0, "model_json": json.dumps(model)})
                for url in urls
            )
        )
    )
    assert [response.status_code for response in responses] == [200, 200]
    assert all(response.json()["validation"]["valid"] for response in responses)
    assert [response.json()["task_id"] for response in responses] == [str(DEFAULT_TASK_ID), task_id]
    edits: httpx.Response = await client.put(
        urls[0], json={"expected_version": 1, "model_json": "{"}
    )
    assert edits.status_code == 200
    assert (await client.get(urls[1])).json()["version"] == 1
    assert (await client.get("/api/chats")).status_code == 200


async def test_model_scope_mismatch_is_retained_without_changing_last_valid(
    client: httpx.AsyncClient,
) -> None:
    raw: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["workspace_id"] = str(WORKSPACE)
    url: str = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"
    assert (
        await client.put(url, json={"expected_version": 0, "model_json": json.dumps(raw)})
    ).json()["validation"]["valid"]
    raw["workspace_id"] = str(uuid4())
    bad_raw: str = json.dumps(raw)
    bad: httpx.Response = await client.put(url, json={"expected_version": 1, "model_json": bad_raw})
    assert bad.status_code == 200
    assert bad.json()["raw_json"] == bad_raw
    assert bad.json()["last_valid_version"] == 1
    assert "workspace_mismatch" in {issue["code"] for issue in bad.json()["validation"]["issues"]}


async def test_unknown_scope_and_client_chosen_repository_are_rejected(
    client: httpx.AsyncClient,
) -> None:
    assert (await client.get(f"/api/tasks/{uuid4()}/architecture-draft")).status_code == 404
    bad: httpx.Response = await client.post(
        f"/api/projects/{PROJECT}/tasks",
        json={
            "title": "Injected",
            "operation_id": str(uuid4()),
            "workspace_id": str(WORKSPACE),
            "repository_id": str(uuid4()),
            "branch_ref": "refs/heads/main",
            "author": "attacker",
        },
    )
    assert bad.status_code == 422
    assert (
        await client.post(
            f"/api/projects/{uuid4()}/tasks",
            json={"title": "Unknown", "operation_id": str(uuid4())},
        )
    ).status_code == 404


async def test_reconciliation_blocks_only_affected_task_and_never_default_chat(
    client: httpx.AsyncClient,
) -> None:
    operation_id: str = str(uuid4())
    second: httpx.Response = await client.post(
        f"/api/projects/{PROJECT}/tasks",
        json={"title": "Independent", "operation_id": operation_id},
    )
    assert second.status_code == 201
    task_id: str = second.json()["task_id"]
    replay: httpx.Response = await client.post(
        f"/api/projects/{PROJECT}/tasks",
        json={"title": "Independent", "operation_id": operation_id},
    )
    assert replay.json() == second.json()
    assert (
        await client.post(
            f"/api/projects/{PROJECT}/tasks",
            json={"title": "Changed", "operation_id": operation_id},
        )
    ).status_code == 409
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        connection: AsyncConnection
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE tasks SET git_state='reconciliation_required' WHERE id=:id"),
                {"id": DEFAULT_TASK_ID},
            )
    finally:
        await engine.dispose()
    raw: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["workspace_id"] = str(WORKSPACE)
    payload: dict[str, object] = {"expected_version": 0, "model_json": json.dumps(raw)}
    blocked: httpx.Response = await client.put(
        f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft", json=payload
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "reconciliation_required"
    assert (
        await client.put(f"/api/tasks/{task_id}/architecture-draft", json=payload)
    ).status_code == 200
    assert (await client.get(f"/api/tasks/{DEFAULT_TASK_ID}")).status_code == 200
    assert (await client.get("/api/chats")).status_code == 200
    assert (await client.get("/api/documents")).status_code == 200


async def test_other_workspace_is_hidden_and_readonly_actor_cannot_prepare(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace: UUID = uuid4()
    project: UUID = uuid4()
    repository: UUID = uuid4()
    foreign_task: UUID = uuid4()
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        connection: AsyncConnection
        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO workspaces VALUES (:id,'Other')"), {"id": workspace}
            )
            await connection.execute(
                text(
                    "INSERT INTO workspace_repositories VALUES (:id,:repository,'sha1','uninitialized')"
                ),
                {"id": workspace, "repository": repository},
            )
            await connection.execute(
                text("INSERT INTO projects VALUES (:id,'Other',:workspace)"),
                {"id": project, "workspace": workspace},
            )
            await connection.execute(
                text(
                    "INSERT INTO tasks(id,project_id,title,repository_id) VALUES (:id,:project,'Foreign',:repository)"
                ),
                {"id": foreign_task, "project": project, "repository": repository},
            )
    finally:
        await engine.dispose()
    assert (await client.get(f"/api/tasks/{foreign_task}/architecture-draft")).status_code == 404
    assert (await client.get(f"/api/tasks/{foreign_task}/decision-memory")).status_code == 404
    for file in ("draft.zip", "A-01.html"):
        assert (
            await client.post(
                f"/api/tasks/{foreign_task}/draft-export/{file}",
                json={
                    "task_id": str(foreign_task),
                    "draft": {"kind": "draft", "version": 1, "digest": "a" * 64},
                    "journal_digest": "b" * 64,
                },
            )
        ).status_code == 404
    assert (
        await client.post(
            f"/api/projects/{project}/tasks",
            json={"title": "Forbidden", "operation_id": str(uuid4())},
        )
    ).status_code == 404
    monkeypatch.setenv("SAA_LOCAL_ACTOR__CAN_WRITE", "false")
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://reader"
        ) as reader,
    ):
        assert (await reader.get(f"/api/tasks/{DEFAULT_TASK_ID}")).status_code == 200
        assert (
            await reader.post(
                f"/api/projects/{PROJECT}/tasks",
                json={"title": "No write", "operation_id": str(uuid4())},
            )
        ).status_code == 403


async def test_task_intent_keys_are_scoped_to_workspace(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace: UUID = uuid4()
    project: UUID = uuid4()
    repository: UUID = uuid4()
    operation: str = str(uuid4())
    first: httpx.Response = await client.post(
        f"/api/projects/{PROJECT}/tasks", json={"title": "First", "operation_id": operation}
    )
    assert first.status_code == 201
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        connection: AsyncConnection
        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO workspaces VALUES (:id,'Other')"), {"id": workspace}
            )
            await connection.execute(
                text(
                    "INSERT INTO workspace_repositories VALUES (:id,:repository,'sha1','uninitialized')"
                ),
                {"id": workspace, "repository": repository},
            )
            await connection.execute(
                text("INSERT INTO projects VALUES (:id,'Other',:workspace)"),
                {"id": project, "workspace": workspace},
            )
    finally:
        await engine.dispose()
    monkeypatch.setenv("SAA_LOCAL_ACTOR__WORKSPACE_ID", str(workspace))
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://other") as other,
    ):
        publications: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        await publications.provision_project(project)
        second: httpx.Response = await other.post(
            f"/api/projects/{project}/tasks", json={"title": "Other", "operation_id": operation}
        )
        assert second.status_code == 201, second.text
        assert second.json()["task_id"] != first.json()["task_id"]
        assert (await other.get("/api/tasks/" + first.json()["task_id"])).status_code == 404


async def test_reconciliation_is_rechecked_after_waiting_for_task_row_lock(
    client: httpx.AsyncClient,
) -> None:
    assert (await client.get(f"/api/tasks/{DEFAULT_TASK_ID}")).status_code == 200
    engine: AsyncEngine
    async with open_scope_engine() as engine:
        sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine, expire_on_commit=False
        )
        holder: AsyncSession
        reader: AsyncSession
        observer: AsyncSession
        async with sessions() as holder, sessions() as reader, sessions() as observer:
            task: TaskRow | None = await holder.scalar(
                select(TaskRow).where(TaskRow.id == DEFAULT_TASK_ID).with_for_update()
            )
            assert task is not None
            task.git_state = "reconciliation_required"
            await holder.flush()

            # An observer may sample activity before the writer starts waiting.
            # PostgreSQL caches this statistics snapshot for its transaction.
            assert not await observer.scalar(
                text(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE datname=current_database() AND cardinality(pg_blocking_pids(pid))>0)"
                )
            )

            writer_pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()
            pending: asyncio.Task[None] = asyncio.create_task(append_test_draft(reader, writer_pid))
            try:
                async with asyncio.timeout(3):
                    await wait_for_task_lock(observer, await writer_pid)
                await holder.commit()
                with pytest.raises(ArchitectureFailure, match="Reconcile"):
                    await pending
            finally:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
    assert (await client.get(f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft")).status_code == 404


async def wait_for_task_lock(observer: AsyncSession, writer_pid: int) -> None:
    # pg_blocking_pids reads live lock state; pg_stat_activity caches its PID set.
    while not await observer.scalar(
        text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"), {"pid": writer_pid}
    ):
        pass


async def append_test_draft(reader: AsyncSession, writer_pid: asyncio.Future[int]) -> None:
    async with reader.begin():
        pid: int | None = await reader.scalar(text("SELECT pg_backend_pid()"))
        assert pid is not None
        writer_pid.set_result(pid)
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            reader, actor=ActorContext.local(DEFAULT_TASK_ID)
        )
        await store.append(DEFAULT_TASK_ID, 0, "{}", None, validation=ValidationResult())


@asynccontextmanager
async def open_scope_engine() -> AsyncGenerator[AsyncEngine]:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_saving_legacy_draft_never_silently_adopts_task_head(
    client: httpx.AsyncClient,
) -> None:
    raw: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["workspace_id"] = str(WORKSPACE)
    model_json: str = json.dumps(raw)
    url: str = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"
    initial: httpx.Response = await client.put(
        url, json={"expected_version": 0, "model_json": model_json}
    )
    assert initial.status_code == 200
    assert initial.json()["validation"]["valid"]
    assert initial.json()["base_head"] is None
    engine: AsyncEngine
    connection: AsyncConnection
    async with open_scope_engine() as engine, engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE tasks SET branch_ref=:branch, base_main_sha=:head, head_sha=:head, git_state='ready' WHERE id=:id"
            ),
            {
                "branch": f"refs/heads/task/{DEFAULT_TASK_ID}",
                "head": "a" * 40,
                "id": DEFAULT_TASK_ID,
            },
        )
    saved: httpx.Response = await client.put(
        url, json={"expected_version": 1, "model_json": model_json}
    )
    assert saved.status_code == 200
    assert saved.json()["base_head"] is None
    original: httpx.Response = await client.get(url + "/revisions/1")
    assert original.json()["raw_json"] == model_json
    assert original.json()["base_head"] is None
    assert original.json()["version"] == 1


async def test_configured_actor_uuid_authorizes_its_workspace(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await client.get(f"/api/tasks/{DEFAULT_TASK_ID}")).status_code == 200
    monkeypatch.setenv("SAA_LOCAL_ACTOR__ID", str(UUID(int=0)))
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://configured"
        ) as configured,
    ):
        assert (await configured.get(f"/api/tasks/{DEFAULT_TASK_ID}")).status_code == 200
