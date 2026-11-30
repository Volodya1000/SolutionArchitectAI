import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic

from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    CancellationSignal,
    ExecutionCancelled,
)


class AsyncioTechnicalExecution:
    def monotonic(self) -> float:
        return monotonic()

    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        *,
        deadline: float | None = None,
        timeout: float | None = None,  # noqa: ASYNC109 - this port implements timeouts.
        cancellation: CancellationSignal | None = None,
    ) -> T:
        limit: float | None = deadline
        if timeout is not None:
            limit = (
                min(deadline, monotonic() + timeout)
                if deadline is not None
                else monotonic() + timeout
            )
        if limit is not None and limit <= monotonic():
            raise TimeoutError
        async with asyncio.timeout_at(limit):
            if cancellation is None:
                return await operation()
            return await self.wait_for_cancellation(operation, cancellation)

    async def wait_for_cancellation[T](
        self, operation: Callable[[], Awaitable[T]], cancellation: CancellationSignal
    ) -> T:
        if cancellation.is_set():
            raise ExecutionCancelled
        task: asyncio.Task[T] = asyncio.ensure_future(operation())
        watcher: asyncio.Task[bool] = asyncio.create_task(cancellation.wait())
        try:
            await asyncio.wait((task, watcher), return_when=asyncio.FIRST_COMPLETED)
            if cancellation.is_set():
                raise ExecutionCancelled
            return await task
        finally:
            task.cancel()
            watcher.cancel()
            await asyncio.gather(task, watcher, return_exceptions=True)

    async def run_sync[T](self, operation: Callable[[], T]) -> T:
        return await asyncio.to_thread(operation)
