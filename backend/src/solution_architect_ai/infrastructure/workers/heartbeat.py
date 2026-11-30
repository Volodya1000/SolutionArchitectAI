import asyncio
from collections.abc import Awaitable, Callable


class AsyncioHeartbeatScheduler:
    async def run(
        self,
        operation: Callable[[], Awaitable[None]],
        heartbeat: Callable[[], Awaitable[None]],
    ) -> None:
        task: asyncio.Task[None] = asyncio.create_task(self.repeat(heartbeat))
        try:
            await operation()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def repeat(self, heartbeat: Callable[[], Awaitable[None]]) -> None:
        while True:
            await asyncio.sleep(1)
            await heartbeat()
