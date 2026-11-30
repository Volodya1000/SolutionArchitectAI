from collections.abc import Awaitable, Callable
from typing import Protocol

from solution_architect_ai.application.retry import GenerationPolicy


class RetryExecutor(Protocol):
    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        policy: GenerationPolicy,
        predicate: Callable[[BaseException], Awaitable[bool]],
    ) -> T: ...
