from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RetrySettings:
    max_attempts: int
    backoff: float
    backoff_max: float
    jitter: float


class RetryExecutor(Protocol):
    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        policy: RetrySettings,
        predicate: Callable[[BaseException], Awaitable[bool]],
    ) -> T: ...
