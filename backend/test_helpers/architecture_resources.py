from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.publication_events import PublicationGate
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView, ImportDraft
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.models.outbound.task_models import (
    ProjectScope,
    RepositoryScope,
    TaskIntent,
)
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.architecture import ScopedArchitectureFactory
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID


@dataclass
class PublicationResources:
    app: FastAPI
    factory: ScopedArchitectureFactory
    service: ArchitecturePublicationService
    binding: TaskBinding
    scope: RepositoryScope
    repository: LocalArchitectureRepository
    drafts: ArchitectureService
    sessions: async_sessionmaker[AsyncSession]
    actor: ActorContext
    workspace: WorkspacePublicationService

    async def publish(self, command: PublishDraft) -> PublicationResult:
        return await self.service.publish(self.binding.task_id, command)

    async def save_model(self, model: ArchitectureModel, version: int) -> DraftView:
        return await self.drafts.import_draft(
            ImportDraft(expected_version=version, model_json=self.drafts.codec.encode(model)),
        )


async def _reserve_branch(sessions: async_sessionmaker[AsyncSession], branch: str) -> None:
    """Model the branch reserved by a historical task before the first Git journal entry."""
    session: AsyncSession
    async with sessions.begin() as session:
        task: TaskRow | None = await session.get(TaskRow, DEFAULT_TASK_ID)
        assert task is not None
        assert task.branch_ref is None
        task.branch_ref = branch


@asynccontextmanager
async def publication_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    observer: PublicationObserver | None = None,
    seed: ArchitectureModel | None = None,
    reserved_branch: str | None = None,
) -> AsyncGenerator[PublicationResources]:
    monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
    gate: PublicationGate = PublicationGate(observer)
    app: FastAPI = create_app(publication_observer=gate)
    if seed is not None:
        seeded_factory: ScopedArchitectureFactory = await app.state.dishka_container.get(
            ScopedArchitectureFactory
        )
        seeded_service: ArchitecturePublicationService = await seeded_factory.publication_for_task(
            DEFAULT_TASK_ID
        )
        await seeded_service.provision_workspace(seed)
    async with app.router.lifespan_context(app):
        factory: ScopedArchitectureFactory = await app.state.dishka_container.get(
            ScopedArchitectureFactory
        )
        service: ArchitecturePublicationService = await factory.publication_for_task(
            DEFAULT_TASK_ID
        )
        await service.provision_workspace(seed)
        sessions: async_sessionmaker[AsyncSession] = await app.state.dishka_container.get(
            async_sessionmaker[AsyncSession]
        )
        if reserved_branch is not None:
            await _reserve_branch(sessions, reserved_branch)
        binding: TaskBinding = await service.initialize(uuid4())
        gate.enabled = True
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        yield PublicationResources(
            app,
            factory,
            service,
            binding,
            RepositoryScope(binding.workspace_id, binding.repository_id),
            repository,
            await factory.for_task(DEFAULT_TASK_ID),
            sessions,
            await app.state.dishka_container.get(ActorContext),
            await app.state.dishka_container.get(WorkspacePublicationService),
        )


async def save_publication_draft(
    resources: PublicationResources, name: str, version: int
) -> DraftView:
    return await resources.save_model(
        ArchitectureModel(resources.scope.workspace_id, name), version
    )


async def prepare_uninitialized_task(
    app: FastAPI, binding: TaskBinding, command: CreateTask, *, base_main_sha: str | None = None
) -> TaskBinding:
    context: StoreContext[TaskStore] = await app.state.dishka_container.get(StoreContext[TaskStore])
    store: TaskStore
    async with context.open() as store:
        project: ProjectScope = await store.resolve_project(
            binding.project_id, binding.workspace_id
        )
        intent: TaskIntent = await store.prepare_task(command, project, base_main_sha=base_main_sha)
        return intent.binding
