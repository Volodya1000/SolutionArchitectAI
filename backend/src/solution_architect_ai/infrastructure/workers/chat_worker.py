import asyncio
import logging
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.internal.workflows.chat_generation import (
    ChatGenerationWorkflow,
)
from solution_architect_ai.application.models.chat_dto import PendingRun
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    ExecutionCancelled,
)
from solution_architect_ai.application.protocols.transaction_protocols import (
    TransactionRetriesExhausted,
)
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity

logger: logging.Logger = logging.getLogger(__name__)


class RunWorker:
    def __init__(self, workflow: ChatGenerationWorkflow, capacity: GenerationCapacity) -> None:
        self.workflow: ChatGenerationWorkflow = workflow
        self.capacity: GenerationCapacity = capacity
        self.active: dict[UUID, asyncio.Task[None]] = {}
        self.stopping: asyncio.Event = asyncio.Event()

    async def recover(self) -> None:
        await self.workflow.recover()

    async def serve(self) -> None:
        group: asyncio.TaskGroup
        async with asyncio.TaskGroup() as group:
            while not self.stopping.is_set():
                try:
                    await self.dispatch(group)
                except StorageUnavailable:
                    logger.warning("worker_database_unavailable")
                except TransactionRetriesExhausted:
                    logger.warning("worker_poll_transaction_conflict")
                try:
                    await asyncio.wait_for(self.stopping.wait(), timeout=0.1)
                except TimeoutError:
                    continue
            task: asyncio.Task[None]
            for task in self.active.values():
                task.cancel()

    async def dispatch(self, group: asyncio.TaskGroup) -> None:
        pending: list[PendingRun] = await self.workflow.transaction_runner.run(
            self.workflow.pending
        )
        run: PendingRun
        for run in pending:
            try:
                await self.dispatch_run(group, run)
            except TransactionRetriesExhausted:
                logger.warning("run_recovery_transaction_conflict run_id=%s", run.id)

    async def dispatch_run(self, group: asyncio.TaskGroup, run: PendingRun) -> None:
        active: asyncio.Task[None] | None = self.active.get(run.id)
        if active is not None:
            if run.status == RunStatus.CANCELLING:
                active.cancel()
            return
        if await self.workflow.recover_run(run) and len(self.active) < self.capacity.concurrency:
            self.active[run.id] = group.create_task(self.execute(run))

    async def execute(self, run: PendingRun) -> None:
        try:
            await self.workflow.execute(run)
        except ExecutionCancelled:
            await self.workflow.cancel(run.id, interrupted=self.stopping.is_set())
            raise asyncio.CancelledError from None
        except asyncio.CancelledError:
            await self.workflow.cancel(run.id, interrupted=self.stopping.is_set())
            raise
        finally:
            self.active.pop(run.id, None)
