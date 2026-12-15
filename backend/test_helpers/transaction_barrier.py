"""Pause a real transaction and release it only once PostgreSQL observes a waiter."""

import asyncio
from collections.abc import Callable, Coroutine

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class TransactionBarrier:
    def __init__(self) -> None:
        self.arrived: asyncio.Future[int] = asyncio.get_running_loop().create_future()
        self.release: asyncio.Event = asyncio.Event()

    async def hold(self, session: AsyncSession) -> None:
        pid: int | None = await session.scalar(text("SELECT pg_backend_pid()"))
        assert pid is not None
        self.arrived.set_result(pid)
        await self.release.wait()

    async def release_when_blocked(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        try:
            async with asyncio.timeout(3):
                pid: int = await self.arrived
                observer: AsyncSession
                async with sessions() as observer:
                    while not await observer.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                            "WHERE datname=current_database() AND :pid = ANY(pg_blocking_pids(pid)))"
                        ),
                        {"pid": pid},
                    ):
                        await observer.rollback()
        finally:
            self.release.set()

    async def compete[LeftT, RightT](
        self,
        sessions: async_sessionmaker[AsyncSession],
        first: Coroutine[object, object, LeftT],
        second: Callable[[], Coroutine[object, object, RightT]],
    ) -> tuple[LeftT | BaseException, RightT | BaseException]:
        holder: asyncio.Task[LeftT] = asyncio.create_task(first)
        waiter: asyncio.Task[RightT] | None = None
        try:
            async with asyncio.timeout(3):
                await self.arrived
            waiter = asyncio.create_task(second())
            await self.release_when_blocked(sessions)
            outcomes: tuple[LeftT | BaseException, RightT | BaseException] = await asyncio.gather(
                holder, waiter, return_exceptions=True
            )
            return outcomes
        finally:
            self.release.set()
            holder.cancel()
            if waiter is not None:
                waiter.cancel()
            await asyncio.gather(
                holder, *([waiter] if waiter is not None else []), return_exceptions=True
            )
