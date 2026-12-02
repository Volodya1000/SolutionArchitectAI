import asyncio
import subprocess  # nosec B404 - Independent real Git writer assertions.
from asyncio.subprocess import Process
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.git import ref_guard
from solution_architect_ai.infrastructure.git.repository import LocalArchitectureRepository
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass(frozen=True)
class RefFixture:
    root: Path
    scope: RepositoryScope
    repository: LocalArchitectureRepository
    branch_ref: str
    head: str
    next_head: str

    def update(self) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(  # nosec B603 B607 - No shell; all arguments are server-owned.
            [
                "git",
                f"--git-dir={self.root / (str(self.scope.repository_id) + '.git')}",
                "-c",
                "core.filesRefLockTimeout=0",
                "update-ref",
                self.branch_ref,
                self.next_head,
                self.head,
            ],
            capture_output=True,
            check=False,
            timeout=5,
        )


@pytest.fixture(name="reference")
async def reference_fixture(tmp_path: Path) -> RefFixture:
    scope: RepositoryScope = RepositoryScope(uuid4(), uuid4())
    repository: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    model: ArchitectureModel = ArchitectureModel(scope.workspace_id, "Before")
    head: str = await repository.provision(scope, model)
    branch_ref: str = "refs/heads/task/" + str(UUID(int=3))
    await repository.create_task_branch(scope, branch_ref, head, uuid4())
    frozen: FrozenCommit = repository.plan_commit(
        scope,
        replace(model, name="After"),
        CommitMetadata(
            uuid4(), UUID(int=3), 1, head, "a" * 64, UUID(int=4), "Architect", "Change", 1, "+0000"
        ),
    )
    await repository.write_objects(scope, frozen)
    return RefFixture(tmp_path, scope, repository, branch_ref, head, frozen.planned_sha)


async def test_guard_prevents_independent_ref_update_until_context_exits(
    reference: RefFixture,
) -> None:
    async with reference.repository.hold_ref(reference.scope, reference.branch_ref, reference.head):
        result: subprocess.CompletedProcess[bytes] = await asyncio.to_thread(reference.update)
        assert result.returncode != 0
        assert b"cannot lock ref" in result.stderr
        assert await reference.repository.read_head(reference.scope, reference.branch_ref) == (
            reference.head
        )

    assert await reference.repository.read_head(reference.scope, reference.branch_ref) == (
        reference.head
    )
    assert (await asyncio.to_thread(reference.update)).returncode == 0
    assert await reference.repository.read_head(reference.scope, reference.branch_ref) == (
        reference.next_head
    )


async def test_guard_denies_entry_when_expected_head_no_longer_matches(
    reference: RefFixture,
) -> None:
    with pytest.raises(ArchitectureFailure) as caught:
        async with reference.repository.hold_ref(
            reference.scope, reference.branch_ref, reference.next_head
        ):
            pytest.fail("A mismatched ref must never enter the protected SQL transaction")

    assert caught.value.code == "git_head_conflict"
    assert (await asyncio.to_thread(reference.update)).returncode == 0


async def test_guard_denies_entry_while_an_independent_git_transaction_holds_ref(
    reference: RefFixture,
) -> None:
    async with reference.repository.hold_ref(reference.scope, reference.branch_ref, reference.head):
        with pytest.raises(ArchitectureFailure) as caught:
            async with reference.repository.hold_ref(
                reference.scope, reference.branch_ref, reference.head
            ):
                pytest.fail("A locked ref must never enter the protected SQL transaction")
        assert caught.value.code == "git_ref_busy"
        assert (
            await reference.repository.read_head(reference.scope, reference.branch_ref)
            == reference.head
        )
    async with reference.repository.hold_ref(reference.scope, reference.branch_ref, reference.head):
        assert (
            await reference.repository.read_head(reference.scope, reference.branch_ref)
            == reference.head
        )
    assert (await asyncio.to_thread(reference.update)).returncode == 0


async def test_guard_rejects_symbolic_task_ref_that_can_move_through_another_ref(
    reference: RefFixture,
) -> None:
    await reference.repository.commands.run(
        reference.scope.repository_id,
        ("symbolic-ref", reference.branch_ref, "refs/heads/main"),
    )
    with pytest.raises(ArchitectureFailure) as caught:
        async with reference.repository.hold_ref(
            reference.scope, reference.branch_ref, reference.head
        ):
            pytest.fail("A symbolic task ref cannot guarantee the resolved HEAD stays unchanged")
    assert caught.value.code == "git_head_conflict"


async def test_guard_aborts_without_ref_mutation_after_protected_operation_fails(
    reference: RefFixture,
) -> None:
    with pytest.raises(ValueError, match="SQL failed"):
        async with reference.repository.hold_ref(
            reference.scope, reference.branch_ref, reference.head
        ):
            raise ValueError("SQL failed")

    assert await reference.repository.read_head(reference.scope, reference.branch_ref) == (
        reference.head
    )
    assert (await asyncio.to_thread(reference.update)).returncode == 0


async def test_cancellation_releases_prepared_ref_before_finishing(
    reference: RefFixture,
) -> None:
    entered: asyncio.Event = asyncio.Event()

    async def protected_operation() -> None:
        async with reference.repository.hold_ref(
            reference.scope, reference.branch_ref, reference.head
        ):
            entered.set()
            await asyncio.Event().wait()

    operation: asyncio.Task[None] = asyncio.create_task(protected_operation())
    await asyncio.wait_for(entered.wait(), timeout=5)
    operation.cancel()
    with pytest.raises(asyncio.CancelledError):
        await operation

    assert await reference.repository.read_head(reference.scope, reference.branch_ref) == (
        reference.head
    )
    assert (await asyncio.to_thread(reference.update)).returncode == 0


async def test_cancelled_guard_waiter_cannot_later_acquire_and_leak_ref_lock(
    reference: RefFixture,
) -> None:
    await reference.repository.commands.run(
        reference.scope.repository_id, ("config", "core.filesRefLockTimeout", "5000")
    )
    started: asyncio.Event = asyncio.Event()

    async def waiting_operation() -> None:
        started.set()
        async with reference.repository.hold_ref(
            reference.scope, reference.branch_ref, reference.head
        ):
            pytest.fail("A cancelled waiter must not enter the protected operation")

    async with reference.repository.hold_ref(reference.scope, reference.branch_ref, reference.head):
        operation: asyncio.Task[None] = asyncio.create_task(waiting_operation())
        await started.wait()
        await asyncio.sleep(0.02)
        operation.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(operation, timeout=2)

    assert (await asyncio.to_thread(reference.update)).returncode == 0


async def test_cancellation_after_git_prepares_before_caller_resumes_releases_lock(
    reference: RefFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared: asyncio.Event = asyncio.Event()
    original_prepare: Callable[[Process, str, str], Awaitable[None]] = ref_guard.prepare_transaction

    async def pause_after_prepare(process: Process, branch_ref: str, expected_sha: str) -> None:
        await original_prepare(process, branch_ref, expected_sha)
        prepared.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(ref_guard, "prepare_transaction", pause_after_prepare)

    async def protected_operation() -> None:
        async with reference.repository.hold_ref(
            reference.scope, reference.branch_ref, reference.head
        ):
            pytest.fail("Cancellation at prepare must prevent entry")

    operation: asyncio.Task[None] = asyncio.create_task(protected_operation())
    await asyncio.wait_for(prepared.wait(), timeout=5)
    operation.cancel()
    with pytest.raises(asyncio.CancelledError):
        await operation
    assert (await asyncio.to_thread(reference.update)).returncode == 0


@pytest.mark.parametrize(
    ("branch_ref", "expected_sha", "error_code"),
    [
        ("main", "a" * 40, "invalid_git_ref"),
        (
            "refs/heads/task/00000000-0000-0000-0000-000000000003\nabort",
            "a" * 40,
            "invalid_git_ref",
        ),
        ("refs/heads/main", "a" * 7, "invalid_git_sha"),
        ("refs/heads/main", "A" * 40, "invalid_git_sha"),
        ("refs/heads/main", "a" * 40 + "\nabort", "invalid_git_sha"),
    ],
)
async def test_guard_validates_ref_and_complete_sha_before_accessing_repository(
    tmp_path: Path, branch_ref: str, expected_sha: str, error_code: str
) -> None:
    repository: LocalArchitectureRepository = LocalArchitectureRepository(
        tmp_path, JsonArchitectureCodec()
    )
    with pytest.raises(ArchitectureFailure) as caught:
        async with repository.hold_ref(RepositoryScope(uuid4(), uuid4()), branch_ref, expected_sha):
            pytest.fail("Invalid Git arguments must never enter the context")
    assert caught.value.code == error_code
