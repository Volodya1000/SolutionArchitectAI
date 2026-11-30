from collections.abc import Iterator
from typing import Final

import pytest

from solution_architect_ai.application.errors.chat_errors import GenerationFailure
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.domain.runs import RunErrorCode
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor


@pytest.mark.anyio
async def test_retry_delays_follow_server_floor_and_capped_exponential_backoff() -> None:
    policy: GenerationPolicy = GenerationPolicy(
        concurrency=1,
        deadline=15,
        retries=3,
        requests=4,
        backoff=1,
        input_budget=100,
        backoff_max=2,
        jitter=0.125,
    )
    delays: list[float] = []
    floors: Iterator[float] = iter((0, 5, 0, 0))

    async def record(delay: float) -> None:
        delays.append(delay)

    async def retryable(error: BaseException) -> bool:
        return isinstance(error, GenerationFailure) and error.retryable

    async def unavailable() -> None:
        raise GenerationFailure(
            RunErrorCode.LLM_UNAVAILABLE, retryable=True, retry_after=next(floors)
        )

    with pytest.raises(GenerationFailure, match=RunErrorCode.LLM_UNAVAILABLE):
        await TenacityRetryExecutor(sleep=record).run(
            unavailable, policy.retry_settings(), retryable
        )
    assert len(delays) == 3
    delay: float
    floor: float
    expected: Final[tuple[int, ...]] = (1, 5, 2)
    for delay, floor in zip(delays, expected, strict=True):
        assert floor <= delay <= floor + policy.jitter


@pytest.mark.anyio
@pytest.mark.parametrize(("retries", "requests"), [(0, 5), (4, 1), (1, 2)])
async def test_exhausted_attempts_do_not_call_retry_predicate(retries: int, requests: int) -> None:
    calls: int = 0
    attempts: int = 0
    policy: GenerationPolicy = GenerationPolicy(1, 15, retries, requests, 0, 100, jitter=0)

    async def unavailable() -> None:
        nonlocal attempts
        attempts += 1
        raise GenerationFailure(RunErrorCode.LLM_UNAVAILABLE, retryable=True)

    async def mutate_budget(_error: BaseException) -> bool:
        nonlocal calls
        calls += 1
        return True

    with pytest.raises(GenerationFailure, match=RunErrorCode.LLM_UNAVAILABLE):
        await TenacityRetryExecutor().run(unavailable, policy.retry_settings(), mutate_budget)
    assert attempts == min(retries + 1, requests)
    assert calls == attempts - 1
