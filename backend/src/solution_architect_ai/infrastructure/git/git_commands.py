import asyncio
import os
import re
import shutil
import subprocess  # nosec B404 - Local Git plumbing with argv and bounded execution.
from pathlib import Path
from typing import Final
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure

SHA: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{40}")


def require_sha(value: str) -> str:
    if SHA.fullmatch(value) is None:
        raise ArchitectureFailure("invalid_git_sha", "Expected a complete SHA-1 commit ID")
    return value


def require_branch(value: str) -> str:
    prefix: str = "refs/heads/task/"
    if value == "refs/heads/main":
        return value
    if not value.startswith(prefix):
        raise ArchitectureFailure("invalid_git_ref", "Expected a server task ref")
    try:
        identifier: UUID = UUID(value[len(prefix) :])
    except ValueError:
        raise ArchitectureFailure("invalid_git_ref", "Expected a server task UUID") from None
    if value != prefix + str(identifier):
        raise ArchitectureFailure("invalid_git_ref", "Expected a canonical task UUID")
    return value


class GitCommands:
    def __init__(self, root: Path) -> None:
        self.root: Path = root.resolve()
        executable: str | None = shutil.which("git")
        if executable is None:
            raise ArchitectureFailure("git_unavailable", "Git CLI is required")
        self.executable: str = executable

    def repository_path(self, repository_id: UUID) -> Path:
        path: Path = self.root / f"{repository_id}.git"
        if path.is_symlink() or path.resolve().parent != self.root:
            raise ArchitectureFailure(
                "git_repository_invalid", "Repository path is not server owned"
            )
        return path

    async def run(
        self,
        repository_id: UUID,
        arguments: tuple[str, ...],
        *,
        payload: bytes | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        return await asyncio.to_thread(self.execute, repository_id, arguments, payload, check)

    def execute(
        self, repository_id: UUID, arguments: tuple[str, ...], payload: bytes | None, check: bool
    ) -> subprocess.CompletedProcess[bytes]:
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
        try:
            result: subprocess.CompletedProcess[bytes] = subprocess.run(  # nosec B603 - Executable resolved once; argv never uses a shell.
                [
                    self.executable,
                    "-c",
                    "core.hooksPath=",
                    f"--git-dir={self.repository_path(repository_id)}",
                    *arguments,
                ],
                input=payload,
                capture_output=True,
                timeout=30,
                env=environment,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ArchitectureFailure("git_unavailable", "Git outcome requires recovery") from error
        if check and result.returncode:
            raise ArchitectureFailure("git_repository_invalid", "Git plumbing failed")
        return result

    async def ref(self, repository_id: UUID, reference: str) -> str | None:
        result: subprocess.CompletedProcess[bytes] = await self.run(
            repository_id, ("rev-parse", "--verify", "--quiet", reference), check=False
        )
        if result.returncode == 1:
            return None
        if result.returncode:
            raise ArchitectureFailure("git_unavailable", "Cannot inspect repository refs")
        return require_sha(result.stdout.decode().strip())
