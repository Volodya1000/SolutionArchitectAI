import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import (
    PublicationResources,
    publication_resources,
    save_publication_draft,
)
from backend.test_helpers.publication_events import PublicationBarrier
from backend.test_helpers.publication_faults import run_crashing_backend
from backend.test_helpers.publication_sources import upload_publication_pin
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    PublicationEvidence,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.persistence.architecture.models import SourceReservationRow
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.architecture.operation_store import operation_value
from solution_architect_ai.persistence.models import TaskRow
from tools.cleanup_publication_staging import cleanup

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def advance_external_head(resources: PublicationResources, original: str) -> str:
    model: ArchitectureModel = (
        await resources.repository.read_revision(resources.scope, original)
    ).model
    external: FrozenCommit = resources.repository.plan_commit(
        resources.scope,
        replace(model, name="Unregistered external writer"),
        CommitMetadata(
            uuid4(),
            resources.binding.task_id,
            1,
            original,
            "a" * 64,
            resources.service.actor.id,
            resources.service.actor.name,
            "External write",
            1,
            "+0000",
        ),
    )
    await resources.repository.write_objects(resources.scope, external)
    await resources.repository.commands.run(
        resources.scope.repository_id,
        ("update-ref", resources.binding.branch_ref or "", external.planned_sha, original),
    )
    return external.planned_sha


async def test_stale_client_can_review_and_accept_registered_head_without_reconciliation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        draft: DraftView = await save_publication_draft(resources, "Selected C1", 0)
        assert resources.binding.head_sha is not None
        original: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Publish C2",
        )
        published: PublicationResult = await resources.publish(original)
        url: str = f"/api/tasks/{resources.binding.task_id}/architecture"
        stale: httpx.Response = await client.post(
            f"{url}/publications",
            json={
                **original.model_dump(mode="json"),
                "operation_id": str(uuid4()),
            },
        )
        assert stale.status_code == 409
        assert (await client.get(url)).json()["binding"]["git_state"] == "ready"
        review: httpx.Response = await client.get(
            f"/api/tasks/{resources.binding.task_id}/architecture-draft/base-review",
            params={"head": published.commit_sha},
        )
        assert review.status_code == 200, review.text
        accepted: httpx.Response = await client.post(
            f"/api/tasks/{resources.binding.task_id}/architecture-draft/accept-base",
            json={
                "operation_id": str(uuid4()),
                "expected_version": draft.version,
                "old_base": draft.base_head,
                "new_head": published.commit_sha,
                "reviewed_diff_digest": review.json()["reviewed_diff_digest"],
            },
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["version"] == 2
        assert accepted.json()["base_head"] == published.commit_sha
        assert (await resources.publish(original)).commit_sha == published.commit_sha


async def test_unknown_head_before_prepare_is_durable_and_isolates_other_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        draft: DraftView = await save_publication_draft(resources, "Keep original draft", 0)
        assert resources.binding.head_sha is not None
        created: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Unaffected neighbor"},
        )
        assert created.status_code == 201
        external: str = await advance_external_head(resources, resources.binding.head_sha)
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Detect external writer",
        )
        url: str = f"/api/tasks/{resources.binding.task_id}/architecture"
        response: httpx.Response = await client.post(
            f"{url}/publications", json=command.model_dump(mode="json")
        )
        assert response.status_code == 409
        session: AsyncSession
        async with resources.sessions() as session:
            task: TaskRow | None = await session.get(TaskRow, resources.binding.task_id)
            other: TaskRow | None = await session.get(TaskRow, UUID(created.json()["task_id"]))
            assert task is not None
            assert other is not None
            assert task.git_state == "reconciliation_required"
            assert task.head_sha == resources.binding.head_sha
            assert other.git_state == "ready"
            assert other.head_sha == resources.binding.head_sha
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.stage == "completed"
            assert row.outcome == "conflict"
            assert row.recovery_status == "reconciliation_required"
            diagnostic: str = operation_value(row).diagnostic or ""
            assert external in diagnostic
            assert command.expected_head in diagnostic
        assert (
            await client.get(
                f"/api/tasks/{resources.binding.task_id}/architecture-draft/base-review",
                params={"head": external},
            )
        ).status_code == 404
        assert (await resources.drafts.get()).raw_json == draft.raw_json
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == external
        )
        assert (
            await resources.repository.read_revision(resources.scope, command.expected_head)
        ).sha == command.expected_head
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/operations/{command.operation_id}"
            )
            is None
        )
        assert (
            await client.post(f"{url}/publications", json=command.model_dump(mode="json"))
        ).status_code == 409


@pytest.mark.parametrize("point", ["after_sql_prepared", "after_staging_ref"])
async def test_external_change_before_cas_rejects_with_negative_proof_and_releases_sources(
    point: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    barrier: PublicationBarrier = PublicationBarrier(point)
    async with publication_resources(tmp_path, monkeypatch, observer=barrier) as resources:
        pin: SourcePin = await upload_publication_pin(resources)
        draft: DraftView = await resources.save_model(
            ArchitectureModel(
                resources.scope.workspace_id, "Preserve unpublished selection", sources=(pin,)
            ),
            0,
        )
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="External CAS race",
        )
        pending: asyncio.Task[PublicationResult] = asyncio.create_task(resources.publish(command))
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 10)
            external: str = await advance_external_head(resources, command.expected_head)
        finally:
            barrier.release.set()
        with pytest.raises(ArchitectureFailure) as caught:
            await pending
        assert caught.value.code == "git_head_conflict"
        session: AsyncSession
        async with resources.sessions() as session:
            task: TaskRow | None = await session.get(TaskRow, resources.binding.task_id)
            assert task is not None
            assert task.git_state == "reconciliation_required"
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.stage == "completed"
            assert row.outcome == "conflict"
            assert row.planned_sha is not None
            assert operation_value(row).evidence is not None
            assert external in (operation_value(row).diagnostic or "")
            assert (
                await session.get(
                    SourceReservationRow,
                    (resources.scope.workspace_id, command.operation_id, pin.version_id),
                )
                is None
            )
            planned: str = row.planned_sha
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == external
        )
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/revisions/{planned}"
            )
            is None
        )
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/operations/{command.operation_id}"
            )
            is None
        )
        assert (await resources.drafts.get()).raw_json == draft.raw_json
        assert (
            await resources.repository.read_revision(resources.scope, command.expected_head)
        ).sha == command.expected_head


async def test_completed_publication_crash_before_cleanup_is_maintained_and_replays_original_sha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Durable result before cleanup", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Crash after SQL completed",
        )
        await run_crashing_backend(resources, command, "before_staging_cleanup", tmp_path)
        session: AsyncSession
        async with resources.sessions() as session:
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.stage == "completed"
            assert row.outcome == "succeeded"
            planned: str | None = row.planned_sha
            assert planned is not None
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/operations/{command.operation_id}"
            )
            == planned
        )
        await cleanup(resources.binding.task_id, command.operation_id)
        await resources.service.recover_operation(command.operation_id)
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/operations/{command.operation_id}"
            )
            is None
        )
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/revisions/{planned}"
            )
            == planned
        )
        assert (await resources.publish(command)).commit_sha == planned
        assert (
            await resources.repository.read_revision(resources.scope, planned)
        ).model.name == "Durable result before cleanup"


@pytest.mark.parametrize("damage", ["transient", "contradictory"])
async def test_cleanup_failure_preserves_success_and_retains_unsafe_staging(
    damage: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    barrier: PublicationBarrier = PublicationBarrier("before_staging_cleanup")
    async with publication_resources(tmp_path, monkeypatch, observer=barrier) as resources:
        await save_publication_draft(resources, "Published despite cleanup failure", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Cleanup cannot undo success",
        )
        original_cleanup: Callable[
            [RepositoryScope, FrozenCommit, str, PublicationEvidence], Awaitable[None]
        ] = resources.repository.cleanup_staging
        pending: asyncio.Task[PublicationResult] = asyncio.create_task(resources.publish(command))
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 10)
            planned: str = await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            if damage == "contradictory":
                await resources.repository.commands.run(
                    resources.scope.repository_id,
                    (
                        "update-ref",
                        f"refs/operations/{command.operation_id}",
                        command.expected_head,
                        planned,
                    ),
                )
            else:

                async def unavailable_cleanup(
                    _scope: RepositoryScope,
                    _frozen: FrozenCommit,
                    _branch_ref: str,
                    _evidence: PublicationEvidence,
                ) -> None:
                    raise TimeoutError("Interrupted cleanup")

                monkeypatch.setattr(resources.repository, "cleanup_staging", unavailable_cleanup)
        finally:
            barrier.release.set()
        published: PublicationResult = await pending
        assert published.commit_sha == planned
        monkeypatch.setattr(resources.repository, "cleanup_staging", original_cleanup)
        assert (await resources.publish(command)) == published
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/revisions/{planned}"
            )
            == planned
        )
        expected_staging: str | None = command.expected_head if damage == "contradictory" else None
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/operations/{command.operation_id}"
            )
            == expected_staging
        )
        session: AsyncSession
        async with resources.sessions() as session:
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.outcome == "succeeded"
            assert row.stage == "completed"
            assert row.recovery_status == "ready"


async def test_cleanup_command_does_not_recover_a_pending_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Must remain pending", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="No recovery from maintenance",
        )
        await run_crashing_backend(resources, command, "after_recipe_freeze", tmp_path)
        with pytest.raises(ValueError, match="Only completed"):
            await cleanup(resources.binding.task_id, command.operation_id)
        assert (await resources.service.get_operation(command.operation_id)).stage == "prepared"
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == command.expected_head
        )


async def test_external_change_with_uncertain_staging_retains_source_reservations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    barrier: PublicationBarrier = PublicationBarrier("after_staging_ref")
    async with publication_resources(tmp_path, monkeypatch, observer=barrier) as resources:
        pin: SourcePin = await upload_publication_pin(resources)
        await resources.save_model(
            ArchitectureModel(
                resources.scope.workspace_id, "Keep uncertain sources", sources=(pin,)
            ),
            0,
        )
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Cannot prove absence",
        )
        pending: asyncio.Task[PublicationResult] = asyncio.create_task(resources.publish(command))
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 10)
            external: str = await advance_external_head(resources, command.expected_head)
            await resources.repository.commands.run(
                resources.scope.repository_id,
                ("update-ref", f"refs/operations/{command.operation_id}", command.expected_head),
            )
        finally:
            barrier.release.set()
        with pytest.raises(ArchitectureFailure) as caught:
            await pending
        assert caught.value.code == "publication_pending"
        session: AsyncSession
        async with resources.sessions() as session:
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.stage == "git_prepared"
            assert row.outcome == "pending"
            assert row.recovery_status == "reconciliation_required"
            assert (
                await session.get(
                    SourceReservationRow,
                    (resources.scope.workspace_id, command.operation_id, pin.version_id),
                )
                is not None
            )
            task: TaskRow | None = await session.get(TaskRow, resources.binding.task_id)
            assert task is not None
            assert task.git_state == "reconciliation_required"
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == external
        )
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, f"refs/operations/{command.operation_id}"
            )
            == command.expected_head
        )
