import asyncio
from typing import Final

import pytest

from solution_architect_ai.infrastructure.concurrency.publication_runner import (
    AsyncioPublicationRunner,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]


async def test_shutdown_finishes_accepted_command_after_caller_cancellation() -> None:
    runner: AsyncioPublicationRunner = AsyncioPublicationRunner()
    started: asyncio.Event = asyncio.Event()
    release: asyncio.Event = asyncio.Event()
    completed: list[str] = []

    async def publish() -> int:
        started.set()
        await release.wait()
        completed.append("published")
        return 42

    caller: asyncio.Task[int] = asyncio.create_task(runner.run(publish))
    try:
        await asyncio.wait_for(started.wait(), 1)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
    finally:
        release.set()
        await runner.stop()

    assert completed == ["published"]
    assert not runner.pending


async def test_command_result_and_failure_reach_the_caller() -> None:
    runner: AsyncioPublicationRunner = AsyncioPublicationRunner()

    async def accepted() -> int:
        return 42

    async def rejected() -> int:
        raise ValueError("publication failed")

    assert await runner.run(accepted) == 42
    with pytest.raises(ValueError, match="publication failed"):
        await runner.run(rejected)
    await runner.stop()
    assert not runner.pending
