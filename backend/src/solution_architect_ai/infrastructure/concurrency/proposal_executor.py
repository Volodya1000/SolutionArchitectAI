import asyncio
import logging
from collections.abc import Awaitable, Callable
from uuid import UUID


class AsyncioProposalExecutor:
    def __init__(self) -> None:
        self.tasks: dict[UUID, asyncio.Task[None]] = {}

    def submit(self, proposal_id: UUID, operation: Callable[[], Awaitable[None]]) -> None:
        if proposal_id in self.tasks:
            return

        async def execute() -> None:
            await operation()

        task: asyncio.Task[None] = asyncio.create_task(execute())
        self.tasks[proposal_id] = task
        task.add_done_callback(lambda completed: self.finished(proposal_id, completed))

    def finished(self, proposal_id: UUID, task: asyncio.Task[None]) -> None:
        self.tasks.pop(proposal_id, None)
        if not task.cancelled() and task.exception() is not None:
            logging.getLogger(__name__).error(
                "proposal_execution_failed proposal_id=%s", proposal_id
            )

    def cancel(self, proposal_id: UUID) -> None:
        task: asyncio.Task[None] | None = self.tasks.get(proposal_id)
        if task is not None:
            task.cancel()

    async def stop(self) -> None:
        tasks: tuple[asyncio.Task[None], ...] = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
