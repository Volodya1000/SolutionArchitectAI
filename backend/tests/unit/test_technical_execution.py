import asyncio
from time import monotonic

import pytest

from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution


@pytest.mark.anyio
async def test_expired_deadline_does_not_start_the_operation() -> None:
    execution: AsyncioTechnicalExecution = AsyncioTechnicalExecution()
    started: bool = False

    async def operate() -> None:
        nonlocal started
        started = True

    with pytest.raises(TimeoutError):
        await execution.run(operate, deadline=monotonic() - 1)
    assert not started


@pytest.mark.anyio
async def test_request_timeout_awaits_upstream_cleanup() -> None:
    execution: AsyncioTechnicalExecution = AsyncioTechnicalExecution()
    closed: bool = False

    async def operate() -> None:
        nonlocal closed
        try:
            await asyncio.Event().wait()
        finally:
            closed = True

    with pytest.raises(TimeoutError):
        await execution.run(operate, timeout=0.01)
    assert closed
