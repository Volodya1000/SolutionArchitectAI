import asyncio
import logging
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.internal.workflows.extraction.execution import (
    ExtractionExecutionWorkflow,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity

logger: logging.Logger = logging.getLogger(__name__)


class ExtractionWorker:
    def __init__(self, workflow: ExtractionExecutionWorkflow, capacity: GenerationCapacity) -> None:
        self.workflow: ExtractionExecutionWorkflow = workflow
        self.capacity: GenerationCapacity = capacity
        self.active: dict[UUID, asyncio.Task[None]] = {}
        self.stopping: asyncio.Event = asyncio.Event()
        self.recovered: bool = False

    async def execute(self, run_id: UUID) -> None:
        try:
            await self.workflow.execute(run_id)
        except asyncio.CancelledError:
            await self.workflow.cancel(run_id, interrupted=self.stopping.is_set())
            raise
        finally:
            self.active.pop(run_id, None)

    async def dispatch(self, group: asyncio.TaskGroup) -> None:
        pending: list[ExtractionView] = await self.workflow.pending()
        run: ExtractionView
        for run in pending:
            await self.dispatch_run(group, run)

    async def dispatch_run(self, group: asyncio.TaskGroup, run: ExtractionView) -> None:
        active: asyncio.Task[None] | None = self.active.get(run.id)
        if active is not None:
            if run.status == RunStatus.CANCELLING:
                active.cancel()
        elif run.status == RunStatus.CANCELLING:
            await self.workflow.finish(run.id, RunStatus.CANCELLED)
        elif len(self.active) < self.capacity.concurrency:
            self.active[run.id] = group.create_task(self.execute(run.id))

    async def serve(self) -> None:
        group: asyncio.TaskGroup
        async with asyncio.TaskGroup() as group:
            while not self.stopping.is_set():
                await self.poll(group)
                try:
                    await asyncio.wait_for(self.stopping.wait(), timeout=0.15)
                except TimeoutError:
                    continue
            task: asyncio.Task[None]
            for task in self.active.values():
                task.cancel()

    async def poll(self, group: asyncio.TaskGroup) -> None:
        try:
            if not self.recovered:
                await self.workflow.recover()
                self.recovered = True
            await self.dispatch(group)
        except StorageUnavailable:
            logger.warning("extraction_database_unavailable")
