from collections.abc import Awaitable, Callable

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    stop_after_attempt,
    wait_exponential,
    wait_random,
)
from tenacity.asyncio.retry import retry_if_exception

from solution_architect_ai.application.errors.chat_errors import GenerationFailure
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetrySettings


class TenacityRetryExecutor:
    def __init__(self, sleep: Callable[[float], Awaitable[None]] | None = None) -> None:
        self.sleep: Callable[[float], Awaitable[None]] | None = sleep

    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        policy: RetrySettings,
        predicate: Callable[[BaseException], Awaitable[bool]],
    ) -> T:
        attempts: int = policy.max_attempts
        exponential: wait_exponential = wait_exponential(
            multiplier=policy.backoff, max=policy.backoff_max
        )
        jitter: wait_random = wait_random(max=policy.jitter)

        def wait(state: RetryCallState) -> float:
            error: BaseException | None = state.outcome.exception() if state.outcome else None
            retry_after: float = error.retry_after if isinstance(error, GenerationFailure) else 0
            return max(exponential(state), retry_after) + jitter(state)

        async def eligible(state: RetryCallState) -> bool:
            # Tenacity normally evaluates retry before stop. Application predicates
            # may persist counters or correction messages, so stop must win first.
            if state.attempt_number >= attempts:
                return False
            return await retry_if_exception(predicate)(state)

        retrying: AsyncRetrying = AsyncRetrying(
            stop=stop_after_attempt(attempts), wait=wait, retry=eligible, reraise=True
        )
        if self.sleep is not None:
            retrying = retrying.copy(sleep=self.sleep)
        return await retrying(operation)
