import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.errors.transaction_errors import TransactionRetriesExhausted
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.infrastructure.workers.chat_title_worker import ChatTitleWorker
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker


@dataclass(frozen=True)
class TaskWorkers:
    chat: RunWorker
    extraction: ExtractionWorker
    titles: ChatTitleWorker
    documents: DocumentService

    def stop(self) -> None:
        self.chat.stopping.set()
        self.extraction.stopping.set()
        self.titles.stopping.set()


class TaskWorkersFactory(Protocol):
    async def workers_for_task(self, task_id: UUID) -> TaskWorkers: ...


logger: logging.Logger = logging.getLogger(__name__)


class TaskWorkerSupervisor:
    """Keep every worker bound to the task authorized before it was created."""

    def __init__(self, tasks: TaskService, factory: TaskWorkersFactory) -> None:
        self.tasks: TaskService = tasks
        self.factory: TaskWorkersFactory = factory
        self.stopping: asyncio.Event = asyncio.Event()
        self.active: dict[UUID, TaskWorkers] = {}

    async def task_ids(self) -> list[UUID]:
        return [
            task.binding.task_id
            for project in await self.tasks.list_projects()
            for task in await self.tasks.list_tasks(project.project_id)
        ]

    async def recover(self) -> None:
        # Finish recovery before accepting new commands. Discovery during normal operation
        # must not classify a freshly queued command as an interrupted process.
        task_id: UUID
        for task_id in await self.task_ids():
            workers: TaskWorkers = await self.factory.workers_for_task(task_id)
            await workers.chat.recover()
            try:
                await workers.documents.recover_uploads()
            except DocumentFailure as error:
                logger.error(
                    "document_recovery_pending task_id=%s code=%s", task_id, error.code.value
                )
            self.active[task_id] = workers

    @staticmethod
    def start_workers(workers: TaskWorkers, group: asyncio.TaskGroup) -> None:
        group.create_task(workers.chat.serve())
        group.create_task(workers.extraction.serve())
        group.create_task(workers.titles.serve())

    async def discover(self, group: asyncio.TaskGroup) -> None:
        task_id: UUID
        for task_id in await self.task_ids():
            if task_id not in self.active:
                workers: TaskWorkers = await self.factory.workers_for_task(task_id)
                self.active[task_id] = workers
                self.start_workers(workers, group)

    async def serve(self) -> None:
        group: asyncio.TaskGroup
        async with asyncio.TaskGroup() as group:
            for workers in self.active.values():
                self.start_workers(workers, group)
            try:
                while not self.stopping.is_set():
                    try:
                        await self.discover(group)
                    except (StorageUnavailable, TransactionRetriesExhausted):
                        logger.warning("task_discovery_database_unavailable")
                    try:
                        await asyncio.wait_for(self.stopping.wait(), timeout=0.5)
                    except TimeoutError:
                        continue
            finally:
                for workers in self.active.values():
                    workers.stop()
