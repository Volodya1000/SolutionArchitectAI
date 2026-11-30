import asyncio
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.infrastructure.git.repository_lock import LocalRepositoryLock

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


async def hold_lock(lock: LocalRepositoryLock, repository_id: UUID) -> None:
    async with lock.acquire(repository_id):
        await asyncio.sleep(0)


async def test_writer_lock_has_bounded_wait_without_blocking_the_event_loop(tmp_path: Path) -> None:
    identifier: UUID = uuid4()
    primary: LocalRepositoryLock = LocalRepositoryLock(tmp_path)
    secondary: LocalRepositoryLock = LocalRepositoryLock(tmp_path, timeout=0.2)
    async with primary.acquire(identifier):
        waiting: asyncio.Task[None] = asyncio.create_task(hold_lock(secondary, identifier))
        await asyncio.sleep(0.02)
        assert not waiting.done()
        with pytest.raises(ArchitectureFailure, match="busy"):
            await waiting
    await hold_lock(secondary, identifier)


async def test_cancelled_waiter_does_not_leak_a_later_acquired_lock(tmp_path: Path) -> None:
    identifier: UUID = uuid4()
    primary: LocalRepositoryLock = LocalRepositoryLock(tmp_path)
    secondary: LocalRepositoryLock = LocalRepositoryLock(tmp_path)
    async with primary.acquire(identifier):
        waiting: asyncio.Task[None] = asyncio.create_task(hold_lock(secondary, identifier))
        await asyncio.sleep(0.02)
        waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    await hold_lock(primary, identifier)
