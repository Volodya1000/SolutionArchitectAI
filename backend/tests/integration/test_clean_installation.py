import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import BinaryIO, Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    ProjectSummary,
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.git_models import FrozenCommit, Revision
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.infrastructure.git.repository_lock import LocalRepositoryLock
from solution_architect_ai.persistence.architecture.operation_store import (
    SqlAlchemyPublicationStore,
)
from solution_architect_ai.persistence.models import WorkspaceRepositoryRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_get_projects_before_startup_does_not_prepare_sql_or_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    app: FastAPI = create_app()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response: httpx.Response = await client.get("/api/projects")
        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["can_create_tasks"] is False
        assert not await asyncio.to_thread(lambda: list((tmp_path / "git").glob("*.git")))
    finally:
        await app.state.dishka_container.close()


async def test_failed_first_preparation_remains_diagnosable_without_writes_from_get(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))

    def unwritable_storage(_lock: LocalRepositoryLock, _repository_id: UUID) -> BinaryIO:
        raise PermissionError("simulated read-only git-data")

    app: FastAPI = create_app()
    with monkeypatch.context() as patch:
        patch.setattr(LocalRepositoryLock, "take", unwritable_storage)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                response: httpx.Response = await client.get("/api/projects")
                repeated: httpx.Response = await client.get("/api/projects")
            assert response.status_code == 200
            assert response.json()[0]["can_create_tasks"] is False
            assert response.json()[0]["setup_error"] == "storage_unavailable"
            assert repeated.json() == response.json()
            assert not await asyncio.to_thread(lambda: list((tmp_path / "git").glob("*.git")))
    recovered: FastAPI = create_app()
    async with recovered.router.lifespan_context(recovered):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=recovered), base_url="http://test"
        ) as client:
            ready: httpx.Response = await client.get("/api/projects")
        assert ready.json()[0]["can_create_tasks"] is True
        assert ready.json()[0]["setup_error"] is None


async def test_partial_uninitialized_repository_is_diagnosed_and_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    service: WorkspacePublicationService = await app.state.dishka_container.get(
        WorkspacePublicationService
    )
    project: ProjectSummary = (await service.list_projects())[0]
    sessions: async_sessionmaker[AsyncSession] = await app.state.dishka_container.get(
        async_sessionmaker[AsyncSession]
    )
    session: AsyncSession
    async with sessions() as session:
        row: WorkspaceRepositoryRow | None = await session.get(
            WorkspaceRepositoryRow, project.workspace_id
        )
        assert row is not None
        repository_path: Path = tmp_path / "git" / f"{row.repository_id}.git"
    await asyncio.to_thread(repository_path.mkdir, parents=True)
    sentinel: Path = repository_path / "retained-data"
    await asyncio.to_thread(sentinel.write_bytes, b"Interrupted legacy preparation")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response: httpx.Response = await client.get("/api/projects")
            repeated: httpx.Response = await client.get("/api/projects")
        assert response.status_code == 200
        assert response.json()[0]["can_create_tasks"] is False
        assert response.json()[0]["setup_error"] == "git_repository_invalid"
        assert repeated.json() == response.json()
        assert await asyncio.to_thread(sentinel.read_bytes) == b"Interrupted legacy preparation"


async def test_ready_project_get_does_not_write_sql_or_git_or_acquire_publication_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        sessions: async_sessionmaker[AsyncSession] = await app.state.dishka_container.get(
            async_sessionmaker[AsyncSession]
        )
        session: AsyncSession
        before: tuple[object, ...]
        async with sessions() as session:
            before = tuple(
                (
                    await session.execute(
                        text(
                            "SELECT repository_id, provisioning_state, xmin::text "
                            "FROM workspace_repositories"
                        )
                    )
                ).one()
            )
        git_before: dict[str, bytes] = {
            path.relative_to(tmp_path).as_posix(): path.read_bytes()
            for path in (tmp_path / "git").rglob("*")
            if path.is_file()
        }
        async with (
            repository.lock.acquire(UUID(str(before[0]))),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            response: httpx.Response = await asyncio.wait_for(client.get("/api/projects"), 2)
        assert response.status_code == 200
        assert response.json()[0]["can_create_tasks"] is True
        async with sessions() as session:
            assert (
                tuple(
                    (
                        await session.execute(
                            text(
                                "SELECT repository_id, provisioning_state, xmin::text "
                                "FROM workspace_repositories"
                            )
                        )
                    ).one()
                )
                == before
            )
        assert {
            path.relative_to(tmp_path).as_posix(): path.read_bytes()
            for path in (tmp_path / "git").rglob("*")
            if path.is_file()
        } == git_before


async def test_project_get_does_not_load_the_architecture_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):

        async def unexpected_read(
            _repository: LocalArchitectureRepository, _scope: RepositoryScope, _sha: str
        ) -> Revision:
            raise AssertionError("Project readiness must not deserialize the architecture model")

        monkeypatch.setattr(LocalArchitectureRepository, "read_revision", unexpected_read)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response: httpx.Response = await client.get("/api/projects")
        assert response.status_code == 200
        assert response.json()[0]["can_create_tasks"] is True


async def test_startup_prepares_first_project_and_parallel_retries_preserve_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):
        service: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        projects: list[ProjectSummary] = await service.list_projects()
        assert len(projects) == 1
        assert projects[0].can_create_tasks
        first: TaskBinding = await service.create_task(
            projects[0].project_id, CreateTask(operation_id=uuid4(), title="First")
        )
        second: TaskBinding = await service.create_task(
            projects[0].project_id, CreateTask(operation_id=uuid4(), title="Second")
        )
        assert first.task_id != second.task_id
        assert first.branch_ref == f"refs/heads/task/first-{first.task_id}"
        assert second.branch_ref == f"refs/heads/task/second-{second.task_id}"
        assert first.git_state == second.git_state == "ready"
        before: bytes = (await repository.commands.run(first.repository_id, ("show-ref",))).stdout
        heads: list[str] = await asyncio.gather(
            *(service.provision_project(projects[0].project_id) for _ in range(4))
        )
        assert heads == [first.base_main_sha] * 4
        assert (await repository.commands.run(first.repository_id, ("show-ref",))).stdout == before
        # A second app instance opens the same database and volumes, without re-seeding.
        restarted: FastAPI = create_app()
        async with restarted.router.lifespan_context(restarted):
            client: httpx.AsyncClient
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=restarted), base_url="http://test"
            ) as client:
                response: httpx.Response = await client.get("/api/projects")
                assert response.status_code == 200
                assert response.json()[0]["can_create_tasks"] is True
                tasks: httpx.Response = await client.get(f"/api/projects/{first.project_id}/tasks")
                assert {item["binding"]["task_id"] for item in tasks.json()} >= {
                    str(first.task_id),
                    str(second.task_id),
                }
        assert (await repository.commands.run(first.repository_id, ("show-ref",))).stdout == before


async def test_lost_previously_ready_repository_is_not_recreated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):
        service: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        project: ProjectSummary = (await service.list_projects())[0]
        first: TaskBinding = await service.create_task(
            project.project_id, CreateTask(operation_id=uuid4(), title="Retained")
        )
        path: Path = repository.commands.repository_path(first.repository_id)
        backup: Path = path.with_suffix(".backup")
        await asyncio.to_thread(path.rename, backup)
        with pytest.raises(ArchitectureFailure, match="Repository volume is missing"):
            await service.provision_project(project.project_id)
        unavailable: ProjectSummary = (await service.list_projects())[0]
        assert not unavailable.can_create_tasks
        assert unavailable.setup_error == "reconciliation_required"
        assert not await asyncio.to_thread(path.exists)
        await asyncio.to_thread(backup.rename, path)
        assert (await service.list_projects())[0].can_create_tasks
        assert (
            await repository.read_head(
                RepositoryScope(first.workspace_id, first.repository_id), first.branch_ref or ""
            )
            == first.head_sha
        )
        sessions: async_sessionmaker[AsyncSession] = await app.state.dishka_container.get(
            async_sessionmaker[AsyncSession]
        )
        session: AsyncSession
        async with sessions() as session:
            row: WorkspaceRepositoryRow | None = await session.get(
                WorkspaceRepositoryRow, first.workspace_id
            )
            assert row is not None
            assert row.provisioning_state == "ready"


async def test_missing_main_commit_is_reported_without_replacing_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):
        service: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        project: ProjectSummary = (await service.list_projects())[0]
        first: TaskBinding = await service.create_task(
            project.project_id, CreateTask(operation_id=uuid4(), title="Keep commit history")
        )
        assert first.base_main_sha is not None
        object_path: Path = (
            repository.commands.repository_path(first.repository_id)
            / "objects"
            / first.base_main_sha[:2]
            / first.base_main_sha[2:]
        )
        backup: Path = tmp_path / "original-commit"
        refs: bytes = (await repository.commands.run(first.repository_id, ("show-ref",))).stdout
        await asyncio.to_thread(object_path.rename, backup)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                response: httpx.Response = await client.get("/api/projects")
            assert response.status_code == 200
            assert response.json()[0]["can_create_tasks"] is False
            assert response.json()[0]["setup_error"] == "git_unavailable"
            with pytest.raises(ArchitectureFailure, match="Task ref is unavailable"):
                await service.create_task(
                    project.project_id, CreateTask(operation_id=uuid4(), title="Must not be added")
                )
            assert not await asyncio.to_thread(object_path.exists)
        finally:
            await asyncio.to_thread(backup.rename, object_path)
        assert (await service.list_projects())[0].can_create_tasks
        assert (await repository.commands.run(first.repository_id, ("show-ref",))).stdout == refs


async def test_startup_repairs_sql_readiness_when_existing_task_refs_prove_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    async with app.router.lifespan_context(app):
        service: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        project: ProjectSummary = (await service.list_projects())[0]
        first: TaskBinding = await service.create_task(
            project.project_id, CreateTask(operation_id=uuid4(), title="Existing history")
        )
        refs: bytes = (await repository.commands.run(first.repository_id, ("show-ref",))).stdout
        sessions: async_sessionmaker[AsyncSession] = await app.state.dishka_container.get(
            async_sessionmaker[AsyncSession]
        )
        session: AsyncSession
        async with sessions.begin() as session:
            row: WorkspaceRepositoryRow | None = await session.get(
                WorkspaceRepositoryRow, first.workspace_id
            )
            assert row is not None
            row.provisioning_state = "uninitialized"
        assert not (await service.list_projects())[0].can_create_tasks
        restarted: FastAPI = create_app()
        async with restarted.router.lifespan_context(restarted):
            recovered: WorkspacePublicationService = await restarted.state.dishka_container.get(
                WorkspacePublicationService
            )
            assert (await recovered.list_projects())[0].can_create_tasks
        async with sessions() as session:
            row = await session.get(WorkspaceRepositoryRow, first.workspace_id)
            assert row is not None
            assert row.provisioning_state == "ready"
        assert (await repository.commands.run(first.repository_id, ("show-ref",))).stdout == refs


async def interrupt_seed(
    _repository: LocalArchitectureRepository, _scope: RepositoryScope, _seed: FrozenCommit
) -> None:
    raise OSError("simulated interrupted seed")


async def interrupt_ack(_store: SqlAlchemyPublicationStore, _workspace_id: UUID) -> None:
    raise OSError("simulated interruption before SQL commit")


async def test_interrupted_git_seed_and_sql_acknowledgment_can_be_retried(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    service: WorkspacePublicationService = await app.state.dishka_container.get(
        WorkspacePublicationService
    )
    repository: LocalArchitectureRepository = await app.state.dishka_container.get(
        LocalArchitectureRepository
    )
    original_write: Callable[
        [LocalArchitectureRepository, RepositoryScope, FrozenCommit], Awaitable[None]
    ] = LocalArchitectureRepository.write_objects
    project: ProjectSummary = (await service.list_projects())[0]

    try:
        with monkeypatch.context() as patch:
            patch.setattr(LocalArchitectureRepository, "write_objects", interrupt_seed)
            with pytest.raises(OSError, match="simulated interrupted seed"):
                await service.provision_project(project.project_id)
            assert not (await service.list_projects())[0].can_create_tasks
            assert not await asyncio.to_thread(lambda: list((tmp_path / "git").glob("*.git")))
        assert LocalArchitectureRepository.write_objects == original_write
        with monkeypatch.context() as patch:
            patch.setattr(SqlAlchemyPublicationStore, "mark_repository_ready", interrupt_ack)
            with pytest.raises(OSError, match="simulated interruption before SQL commit"):
                await service.provision_project(project.project_id)
            assert not (await service.list_projects())[0].can_create_tasks
        directories: list[Path] = await asyncio.to_thread(
            lambda: list((tmp_path / "git").glob("*.git"))
        )
        assert len(directories) == 1
        repository_id: UUID = UUID(directories[0].stem)
        before: bytes = (await repository.commands.run(repository_id, ("show-ref",))).stdout
        await service.provision_project(project.project_id)
        assert (await service.list_projects())[0].can_create_tasks
        assert (await repository.commands.run(repository_id, ("show-ref",))).stdout == before
    finally:
        await app.state.dishka_container.close()


async def test_parallel_first_creation_provisions_once_and_keeps_independent_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    app: FastAPI = create_app()
    try:
        service: WorkspacePublicationService = await app.state.dishka_container.get(
            WorkspacePublicationService
        )
        tasks: TaskService = await app.state.dishka_container.get(TaskService)
        project: ProjectSummary = (await tasks.list_projects())[0]
        assert not project.can_create_tasks
        bindings: list[TaskBinding] = await asyncio.gather(
            *(
                service.create_task(
                    project.project_id, CreateTask(operation_id=uuid4(), title=f"Parallel {index}")
                )
                for index in range(4)
            )
        )
        assert len({binding.task_id for binding in bindings}) == 4
        assert len({binding.branch_ref for binding in bindings}) == 4
        assert {binding.git_state for binding in bindings} == {"ready"}
        assert len({binding.base_main_sha for binding in bindings}) == 1
        assert (await service.list_projects())[0].can_create_tasks
    finally:
        await app.state.dishka_container.close()
