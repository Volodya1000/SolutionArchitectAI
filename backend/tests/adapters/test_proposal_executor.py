import asyncio
from typing import Final
from uuid import uuid4

import pytest

from solution_architect_ai.infrastructure.concurrency.proposal_executor import (
    AsyncioProposalExecutor,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]


async def test_shutdown_awaits_expiry_cancellation_and_stops_generation() -> None:
    executor: AsyncioProposalExecutor = AsyncioProposalExecutor()
    recovered: asyncio.Event = asyncio.Event()
    entered: asyncio.Event = asyncio.Event()
    released: asyncio.Event = asyncio.Event()
    generation_entered: asyncio.Event = asyncio.Event()
    generation_released: asyncio.Event = asyncio.Event()

    async def recover() -> None:
        recovered.set()

    async def expire() -> None:
        assert recovered.is_set()
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            released.set()

    async def generate() -> None:
        generation_entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            generation_released.set()

    async with asyncio.timeout(3):
        async with executor.lifespan(recover, expire):
            assert recovered.is_set()
            executor.submit(uuid4(), generate)
            await generation_entered.wait()
            await entered.wait()

    assert released.is_set()
    assert generation_released.is_set()
    assert not executor.tasks
