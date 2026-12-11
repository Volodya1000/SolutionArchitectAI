import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Final
from uuid import UUID

from tenacity import AsyncRetrying, retry_if_exception, wait_fixed

from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    log_proposal_failure,
)
from solution_architect_ai.infrastructure.resilience.transaction_retry import transaction_conflict

logger: Final[logging.Logger] = logging.getLogger(__name__)


def retryable_persistence_failure(error: BaseException) -> bool:
    return isinstance(error, StorageUnavailable) or transaction_conflict(error)


class AsyncioProposalExecutor:
    def __init__(self) -> None:
        self.tasks: dict[UUID, asyncio.Task[None]] = {}

    @asynccontextmanager
    async def lifespan(
        self,
        recover: Callable[[], Awaitable[None]],
        expire: Callable[[], Awaitable[None]],
    ) -> AsyncGenerator[None]:
        await recover()
        expiry: asyncio.Task[None] = asyncio.create_task(self.watch_expiry(expire))
        try:
            yield
        finally:
            expiry.cancel()
            await asyncio.gather(expiry, return_exceptions=True)
            await self.stop()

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
        if not task.cancelled():
            error: BaseException | None = task.exception()
            if error is not None:
                log_proposal_failure(logger, error, proposal_id)

    async def retry_persistence[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        # The caller limits the elapsed time. Each attempt opens a fresh store context.
        retrying: AsyncRetrying = AsyncRetrying(
            retry=retry_if_exception(retryable_persistence_failure), wait=wait_fixed(0.2)
        )
        return await retrying(operation)

    async def watch_expiry(self, operation: Callable[[], Awaitable[None]]) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                await operation()
            # pylint: disable-next=broad-exception-caught
            except Exception as error:  # noqa: BLE001 - retry expiry after a broken sweep.
                log_proposal_failure(logger, error, None)

    def cancel(self, proposal_id: UUID) -> None:
        task: asyncio.Task[None] | None = self.tasks.get(proposal_id)
        if task is not None:
            task.cancel()

    async def stop(self) -> None:
        tasks: tuple[asyncio.Task[None], ...] = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
