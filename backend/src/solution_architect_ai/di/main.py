import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from dishka import AsyncContainer, make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalExecutor
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.config.models import Mode
from solution_architect_ai.config.settings import Settings, load_settings
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.architecture import ArchitectureProvider
from solution_architect_ai.di.providers.chat_titles import ChatTitleProvider
from solution_architect_ai.di.providers.diagrams import DiagramProvider
from solution_architect_ai.di.providers.discussions import DiscussionProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.di.providers.model_settings import ModelSettingsProvider
from solution_architect_ai.di.providers.overview import OverviewProvider
from solution_architect_ai.di.providers.proposals import ProposalProvider
from solution_architect_ai.di.providers.sketches import SketchProvider
from solution_architect_ai.di.providers.task_scope import TaskScopeProvider
from solution_architect_ai.infrastructure.workers.architecture_recovery_worker import (
    ArchitectureRecoveryWorker,
)
from solution_architect_ai.infrastructure.workers.task_workers import TaskWorkerSupervisor
from solution_architect_ai.presentation.api import create_http_app
from solution_architect_ai.presentation.error_handlers import register_error_handlers


def bootstrap() -> Settings:
    root: Path = Path(os.environ.get("SAA_CONFIG_ROOT", ".")).resolve()
    try:
        mode: Mode = TypeAdapter(Mode).validate_python(os.environ.get("SAA_MODE", "production"))
    except ValidationError:
        raise ValueError("Invalid bootstrap mode") from None
    return load_settings(root, mode)


def create_app(
    *,
    publication_observer: PublicationObserver | None = None,
    restart: Callable[[], None] | None = None,
) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings: Settings = bootstrap()
    container: AsyncContainer = make_async_container(
        AppProvider(),
        ModelSettingsProvider(settings, restart),
        DocumentProvider(),
        ExtractionProvider(),
        ChatTitleProvider(),
        DiscussionProvider(),
        ArchitectureProvider(publication_observer),
        DiagramProvider(),
        SketchProvider(),
        OverviewProvider(),
        ProposalProvider(),
        TaskScopeProvider(),
        context={Settings: settings},
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        required_tasks: list[asyncio.Task[None]] = []
        _app.state.worker_tasks = required_tasks
        try:
            workspace: WorkspacePublicationService = await container.get(
                WorkspacePublicationService
            )
            await workspace.prepare_projects()
            async with workers(container, required_tasks):
                yield
        finally:
            await container.close()

    app: FastAPI = create_http_app(lifespan=lifespan)
    register_error_handlers(app)
    setup_dishka(container, app)
    return app


@asynccontextmanager
async def workers(
    container: AsyncContainer, required_tasks: list[asyncio.Task[None]] | None = None
) -> AsyncGenerator[None]:
    supervisor: TaskWorkerSupervisor = await container.get(TaskWorkerSupervisor)
    architecture: ArchitectureRecoveryWorker = await container.get(ArchitectureRecoveryWorker)
    await container.get(ProposalExecutor)
    await architecture.recover()
    await supervisor.recover()
    group: asyncio.TaskGroup
    async with asyncio.TaskGroup() as group:
        scoped_task: asyncio.Task[None] = group.create_task(supervisor.serve())
        architecture_task: asyncio.Task[None] = group.create_task(architecture.serve())
        if required_tasks is not None:
            required_tasks.extend((scoped_task, architecture_task))
        try:
            yield
        finally:
            supervisor.stopping.set()
            architecture.stopping.set()
