import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    ProjectSummary,
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.git_models import FrozenCommit
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.persistence.architecture.operation_store import (
    SqlAlchemyPublicationStore,
)
from solution_architect_ai.persistence.models import WorkspaceRepositoryRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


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
        assert first.branch_ref != second.branch_ref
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

    async def interrupt_seed(
        _repository: LocalArchitectureRepository, _scope: RepositoryScope, _seed: FrozenCommit
    ) -> None:
        raise OSError("simulated interrupted seed")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(LocalArchitectureRepository, "write_objects", interrupt_seed)
            failed: ProjectSummary = (await service.list_projects())[0]
            assert failed.setup_error == "storage_unavailable"
            assert not await asyncio.to_thread(lambda: list((tmp_path / "git").glob("*.git")))
        assert LocalArchitectureRepository.write_objects == original_write
        with monkeypatch.context() as patch:

            async def interrupt_ack(
                _store: SqlAlchemyPublicationStore, _workspace_id: UUID
            ) -> None:
                raise OSError("simulated interruption before SQL commit")

            patch.setattr(SqlAlchemyPublicationStore, "mark_repository_ready", interrupt_ack)
            assert (await service.list_projects())[0].setup_error == "storage_unavailable"
        directories: list[Path] = await asyncio.to_thread(
            lambda: list((tmp_path / "git").glob("*.git"))
        )
        assert len(directories) == 1
        repository_id: UUID = UUID(directories[0].stem)
        before: bytes = (await repository.commands.run(repository_id, ("show-ref",))).stdout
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
