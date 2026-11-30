from collections.abc import Awaitable, Callable
from typing import Protocol


class CancellationSignal(Protocol):
    def is_set(self) -> bool: ...

    async def wait(self) -> bool: ...


class ExecutionCancelled(Exception):
    """Execution was stopped by its explicit cancellation signal."""


class TechnicalExecution(Protocol):
    def monotonic(self) -> float: ...

    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        *,
        deadline: float | None = None,
        timeout: float | None = None,  # noqa: ASYNC109 - this port implements timeouts.
        cancellation: CancellationSignal | None = None,
    ) -> T: ...

    async def run_sync[T](self, operation: Callable[[], T]) -> T: ...
