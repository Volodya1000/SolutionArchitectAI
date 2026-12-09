import asyncio
import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from dishka import AsyncContainer, make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalExecutor
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.config.models import Mode
from solution_architect_ai.config.settings import Settings, load_settings
from solution_architect_ai.di.architecture import ArchitectureProvider
from solution_architect_ai.di.chat_titles import ChatTitleProvider
from solution_architect_ai.di.diagrams import DiagramProvider
from solution_architect_ai.di.discussions import DiscussionProvider
from solution_architect_ai.di.documents import DocumentProvider
from solution_architect_ai.di.extraction import ExtractionProvider
from solution_architect_ai.di.overview import OverviewProvider
from solution_architect_ai.di.proposals import ProposalProvider
from solution_architect_ai.di.providers import AppProvider
from solution_architect_ai.infrastructure.workers.architecture_recovery_worker import (
    ArchitectureRecoveryWorker,
)
from solution_architect_ai.infrastructure.workers.chat_title_worker import ChatTitleWorker
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.presentation.api import create_http_app
from solution_architect_ai.presentation.error_handlers import register_error_handlers


def bootstrap() -> Settings:
    root: Path = Path(os.environ.get("SAA_CONFIG_ROOT", ".")).resolve()
    try:
        mode: Mode = TypeAdapter(Mode).validate_python(os.environ.get("SAA_MODE", "production"))
    except ValidationError:
        raise ValueError("Invalid bootstrap mode") from None
    return load_settings(root, mode)


def create_app(*, publication_observer: PublicationObserver | None = None) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings: Settings = bootstrap()
    container: AsyncContainer = make_async_container(
        AppProvider(),
        DocumentProvider(),
        ExtractionProvider(),
        ChatTitleProvider(),
        DiscussionProvider(),
        ArchitectureProvider(publication_observer),
        DiagramProvider(),
        OverviewProvider(),
        ProposalProvider(),
        context={Settings: settings},
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        required_tasks: list[asyncio.Task[None]] = []
        _app.state.worker_tasks = required_tasks
        try:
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
    worker: RunWorker = await container.get(RunWorker)
    extraction: ExtractionWorker = await container.get(ExtractionWorker)
    titles: ChatTitleWorker = await container.get(ChatTitleWorker)
    documents: DocumentService = await container.get(DocumentService)
    architecture: ArchitectureRecoveryWorker = await container.get(ArchitectureRecoveryWorker)
    await container.get(ProposalExecutor)
    await worker.recover()
    await architecture.recover()
    try:
        await documents.recover_uploads()
    except DocumentFailure as error:
        logging.getLogger(__name__).error("document_recovery_pending code=%s", error.code.value)
    group: asyncio.TaskGroup
    async with asyncio.TaskGroup() as group:
        chat_task: asyncio.Task[None] = group.create_task(worker.serve())
        title_task: asyncio.Task[None] = group.create_task(titles.serve())
        extraction_task: asyncio.Task[None] = group.create_task(extraction.serve())
        architecture_task: asyncio.Task[None] = group.create_task(architecture.serve())
        if required_tasks is not None:
            required_tasks.extend((chat_task, extraction_task, architecture_task, title_task))
        try:
            yield
        finally:
            worker.stopping.set()
            titles.stopping.set()
            extraction.stopping.set()
            architecture.stopping.set()
