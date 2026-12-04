import asyncio
import os
from asyncio.subprocess import PIPE, Process
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.infrastructure.git.git_commands import GitCommands


async def settle[T](pending: asyncio.Task[T]) -> tuple[T, bool]:
    """Finish resource cleanup even if the owner receives another cancellation."""
    cancelled: bool = False
    while True:
        try:
            return await asyncio.shield(pending), cancelled
        except asyncio.CancelledError:
            if pending.cancelled():
                raise
            cancelled = True


async def abort_transaction(process: Process) -> None:
    try:
        await asyncio.wait_for(process.communicate(b"abort\n"), timeout=5)
        return
    except (OSError, TimeoutError):
        pass
    # SIGTERM lets Git remove any lock acquired before an interrupted prepare.
    with suppress(ProcessLookupError):
        process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except TimeoutError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()


async def release_transaction(process: Process) -> None:
    pending: asyncio.Task[None] = asyncio.create_task(abort_transaction(process))
    cancelled: bool
    _, cancelled = await settle(pending)
    if cancelled:
        raise asyncio.CancelledError


async def start_transaction(commands: GitCommands, repository_id: UUID) -> Process:
    environment: dict[str, str] = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    environment.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    pending: asyncio.Task[Process] = asyncio.create_task(
        asyncio.create_subprocess_exec(
            commands.executable,
            "-c",
            "core.hooksPath=",
            "-c",
            "core.filesRefLockTimeout=100",
            f"--git-dir={commands.repository_path(repository_id)}",
            "update-ref",
            "--no-deref",
            "--stdin",
            stdin=PIPE,
            stdout=PIPE,
            stderr=PIPE,
            env=environment,
        )
    )
    try:
        return await asyncio.shield(pending)
    except asyncio.CancelledError:
        process: Process
        process, _ = await settle(pending)
        await release_transaction(process)
        raise
    except OSError as error:
        raise ArchitectureFailure("git_unavailable", "Cannot start Git ref verification") from error


async def prepare_transaction(process: Process, branch_ref: str, expected_sha: str) -> None:
    if process.stdin is None or process.stdout is None:
        raise ArchitectureFailure("git_unavailable", "Git verification pipes are unavailable")
    try:
        process.stdin.write(f"start\nverify {branch_ref} {expected_sha}\nprepare\n".encode())
        await asyncio.wait_for(process.stdin.drain(), timeout=30)
        started: bytes = await asyncio.wait_for(process.stdout.readline(), timeout=30)
        prepared: bytes = await asyncio.wait_for(process.stdout.readline(), timeout=30)
    except (OSError, TimeoutError) as error:
        raise ArchitectureFailure(
            "git_unavailable", "Cannot prepare Git ref verification"
        ) from error
    if started != b"start: ok\n" or prepared != b"prepare: ok\n":
        raise ArchitectureFailure("git_head_conflict", "Task ref changed or is locked by a writer")


@asynccontextmanager
async def hold_git_ref(
    commands: GitCommands, repository_id: UUID, branch_ref: str, expected_sha: str
) -> AsyncIterator[None]:
    """Hold Git's own ref lock with a verify-only transaction; never commit it."""
    process: Process = await start_transaction(commands, repository_id)
    try:
        await prepare_checked_ref(commands, repository_id, branch_ref, expected_sha, process)
        # With --no-deref Git locks the named ref, so a symbolic target must be
        # rejected while that lock prevents it being replaced by a direct ref.
        symbolic: int = (
            await commands.run(repository_id, ("symbolic-ref", "--quiet", branch_ref), check=False)
        ).returncode
        if symbolic != 1:
            raise ArchitectureFailure("git_head_conflict", "Task ref must be a direct branch ref")
        yield
    finally:
        await release_transaction(process)


async def prepare_checked_ref(
    commands: GitCommands, repository_id: UUID, branch_ref: str, expected_sha: str, process: Process
) -> None:
    try:
        await prepare_transaction(process, branch_ref, expected_sha)
    except ArchitectureFailure as error:
        if error.code == "git_head_conflict" and await unchanged_direct_ref(
            commands, repository_id, branch_ref, expected_sha
        ):
            raise ArchitectureFailure(
                "git_ref_busy", "Task ref verification is temporarily unavailable; retry acceptance"
            ) from None
        raise


async def unchanged_direct_ref(
    commands: GitCommands, repository_id: UUID, branch_ref: str, expected_sha: str
) -> bool:
    symbolic: int = (
        await commands.run(repository_id, ("symbolic-ref", "--quiet", branch_ref), check=False)
    ).returncode
    return symbolic == 1 and await commands.ref(repository_id, branch_ref) == expected_sha
