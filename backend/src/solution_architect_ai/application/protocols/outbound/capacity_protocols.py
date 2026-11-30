from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol


class CapacityGate(Protocol):
    def hold(self) -> AbstractAsyncContextManager[None]: ...


class HeartbeatScheduler(Protocol):
    async def run(
        self,
        operation: Callable[[], Awaitable[None]],
        heartbeat: Callable[[], Awaitable[None]],
    ) -> None: ...
