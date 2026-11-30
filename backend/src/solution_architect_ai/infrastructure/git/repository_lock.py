import asyncio
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure


def lock_file(handle: BinaryIO) -> None:
    if sys.platform == "win32":
        # Windows stdlib module is unavailable to Pylint on the Linux CI host.
        import msvcrt  # pylint: disable=import-outside-toplevel,import-error

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        # POSIX stdlib module is unavailable to Pylint on the Windows host.
        import fcntl  # pylint: disable=import-outside-toplevel,import-error

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def wait_for_lock(handle: BinaryIO, timeout: float) -> None:
    deadline: float = time.monotonic() + timeout
    while True:
        try:
            lock_file(handle)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise ArchitectureFailure("publication_busy", "Repository writer is busy") from None
            time.sleep(0.01)


class LocalRepositoryLock:
    def __init__(self, root: Path, timeout: float = 2.0) -> None:
        self.root: Path = root.resolve()
        self.timeout: float = timeout

    def take(self, repository_id: UUID) -> BinaryIO:
        self.root.mkdir(parents=True, exist_ok=True)
        path: Path = self.root / f"{repository_id}.lock"
        if path.is_symlink():
            raise ArchitectureFailure(
                "git_repository_invalid", "Repository lock is not server owned"
            )
        handle: BinaryIO = path.open("a+b")
        if path.stat().st_size == 0:
            handle.write(b"\0")
            handle.flush()
        try:
            wait_for_lock(handle, self.timeout)
            return handle
        except BaseException:
            handle.close()
            raise

    @asynccontextmanager
    async def acquire(self, repository_id: UUID) -> AsyncIterator[None]:
        pending: asyncio.Task[BinaryIO] = asyncio.create_task(
            asyncio.to_thread(self.take, repository_id)
        )
        handle: BinaryIO
        try:
            handle = await asyncio.shield(pending)
        except asyncio.CancelledError:
            try:
                handle = await pending
            except ArchitectureFailure:
                raise asyncio.CancelledError from None
            handle.close()
            raise
        try:
            yield
        finally:
            await asyncio.to_thread(handle.close)
