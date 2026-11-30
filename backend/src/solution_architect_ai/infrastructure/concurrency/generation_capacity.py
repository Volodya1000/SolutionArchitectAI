import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class GenerationCapacity:
    def __init__(self, concurrency: int) -> None:
        self.concurrency: int = concurrency
        self.slots: asyncio.Semaphore = asyncio.Semaphore(concurrency)

    @asynccontextmanager
    async def hold(self) -> AsyncIterator[None]:
        async with self.slots:
            yield
