import asyncio
from collections.abc import Awaitable, Callable
from typing import cast


class AsyncioPublicationRunner:
    """Own accepted commands independently of an HTTP request's cancellation."""

    def __init__(self) -> None:
        self.pending: set[asyncio.Task[object]] = set()

    async def run[ResultT](self, command: Callable[[], Awaitable[ResultT]]) -> ResultT:
        async def execute() -> object:
            return await command()

        task: asyncio.Task[object] = asyncio.create_task(execute())
        self.pending.add(task)
        task.add_done_callback(self.finished)
        return cast(ResultT, await asyncio.shield(task))

    def finished(self, task: asyncio.Task[object]) -> None:
        self.pending.discard(task)
        if not task.cancelled():
            task.exception()

    async def stop(self) -> None:
        if not self.pending:
            return
        done: set[asyncio.Task[object]]
        remaining: set[asyncio.Task[object]]
        done, remaining = await asyncio.wait(self.pending, timeout=30)
        del done
        for task in remaining:
            task.cancel()
        await asyncio.gather(*remaining, return_exceptions=True)
