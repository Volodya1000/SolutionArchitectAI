import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import (
    publication_resources,
    save_publication_draft,
)
from backend.test_helpers.publication_database_outage import PublicationDatabaseOutage
from backend.test_helpers.publication_events import PublicationBarrier
from backend.test_helpers.publication_faults import run_crashing_backend
from backend.test_helpers.publication_sources import upload_publication_pin
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationView,
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.persistence.architecture.models import SourceReservationRow
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_recovery_rejects_a_stored_operation_outside_the_live_task_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Recovery authorization", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Preserve journal scope",
        )
        await resources.publish(command)
        store: ArchitecturePublicationStore
        async with resources.service.context.open() as store:
            operation: ArchitectureOperation | None = await store.publication.find_operation(
                resources.scope.workspace_id, command.operation_id
            )
        assert operation is not None
        original: TaskBinding = operation.intent.binding
        with pytest.raises(ValueError, match="Git branch must belong to the task"):
            replace(original, branch_ref="refs/heads/main")
        changed: TaskBinding
        for changed in (
            replace(original, workspace_id=uuid4()),
            replace(original, repository_id=uuid4()),
        ):
            mismatched: ArchitectureOperation = replace(
                operation, intent=replace(operation.intent, binding=changed)
            )
            with pytest.raises(ValueError, match="Stored operation scope"):
                await resources.factory.service_for_recovery(mismatched)

        recovered: ArchitecturePublicationService = await resources.factory.service_for_recovery(
            operation
        )
        assert recovered.actor == operation.intent.actor
        assert recovered.binding.workspace_id == original.workspace_id
        assert recovered.binding.repository_id == original.repository_id
        assert recovered.binding.branch_ref == original.branch_ref


async def test_missing_retention_after_known_publish_cannot_repeat_cas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Known Git publication", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Known publication before SQL gap",
        )
        await run_crashing_backend(resources, command, "before_result_sql_commit", tmp_path)
        session: AsyncSession
        async with resources.sessions() as session:
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.stage == "git_published"
            planned: str | None = row.planned_sha
            assert planned is not None
        await resources.repository.commands.run(
            resources.scope.repository_id,
            ("update-ref", "-d", f"refs/revisions/{planned}", planned),
        )
        await resources.repository.commands.run(
            resources.scope.repository_id,
            ("update-ref", resources.binding.branch_ref or "", command.expected_head, planned),
        )
        recovered: OperationView = await resources.service.recover_operation(command.operation_id)
        assert recovered.recovery_status == "reconciliation_required"
        assert recovered.outcome == "pending"
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == command.expected_head
        )


async def test_two_recovery_workers_use_the_same_frozen_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Two recovery workers", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="One frozen recipe",
        )
        await run_crashing_backend(resources, command, "after_recipe_freeze", tmp_path)
        second: ArchitecturePublicationService = await resources.factory.publication_for_task(
            resources.binding.task_id
        )
        recovered: list[OperationView] = list(
            await asyncio.gather(
                resources.service.recover_operation(command.operation_id),
                second.recover_operation(command.operation_id),
            )
        )
        assert recovered[0].result == recovered[1].result
        assert recovered[0].stage == "completed"


async def test_cancelled_request_keeps_owned_publication_alive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    barrier: PublicationBarrier = PublicationBarrier("after_sql_prepared")
    async with publication_resources(tmp_path, monkeypatch, observer=barrier) as resources:
        await save_publication_draft(resources, "Survives request cancellation", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Accepted human command",
        )
        request: asyncio.Task[PublicationResult] = asyncio.create_task(resources.publish(command))
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 5)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
        finally:
            barrier.release.set()
        published: PublicationResult = await asyncio.wait_for(resources.publish(command), 10)
        assert (await resources.service.get_operation(command.operation_id)).stage == "completed"
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == published.commit_sha
        )


async def test_real_database_outage_after_cas_preserves_the_original_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outage: PublicationDatabaseOutage = PublicationDatabaseOutage(bootstrap().database)
    async with publication_resources(tmp_path, monkeypatch, observer=outage) as resources:
        await save_publication_draft(resources, "Survives PostgreSQL outage", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="CAS followed by SQL outage",
        )
        try:
            with pytest.raises(StorageUnavailable):
                await resources.publish(command)
            published_sha: str = await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            assert published_sha != command.expected_head
            assert (
                await resources.repository.commands.ref(
                    resources.scope.repository_id, f"refs/revisions/{published_sha}"
                )
                == published_sha
            )
        finally:
            await outage.restore()
        recovered: OperationView = await resources.service.recover_operation(command.operation_id)
        assert recovered.stage == "completed"
        assert (await resources.publish(command)).commit_sha == published_sha


@pytest.mark.parametrize("descendant", [True, False])
async def test_external_ref_advance_preserves_original_result_and_blocks_unknown_head(
    descendant: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Original selected snapshot", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Original publication",
        )
        await run_crashing_backend(resources, command, "after_ref_cas", tmp_path)
        original: str = await resources.repository.read_head(
            resources.scope, resources.binding.branch_ref or ""
        )
        model: ArchitectureModel = (
            await resources.repository.read_revision(resources.scope, original)
        ).model
        external: FrozenCommit = resources.repository.plan_commit(
            resources.scope,
            replace(model, name="External branch writer"),
            CommitMetadata(
                uuid4(),
                resources.binding.task_id,
                2,
                original if descendant else command.expected_head,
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
        recovered: OperationView = await resources.service.recover_operation(command.operation_id)
        assert isinstance(recovered.result, PublicationResult)
        assert recovered.result.commit_sha == original
        assert recovered.recovery_status == "reconciliation_required"
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == external.planned_sha
        )
        with pytest.raises(ArchitectureFailure) as blocked:
            await save_publication_draft(resources, "Blocked pending reconciliation", 1)
        assert blocked.value.code == "reconciliation_required"


@pytest.mark.parametrize("damage", ["staging", "volume"])
async def test_ambiguous_storage_damage_blocks_writes_and_retains_sources(
    damage: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        pin: SourcePin = await upload_publication_pin(resources)
        await resources.save_model(
            ArchitectureModel(
                resources.scope.workspace_id, "Pending source evidence", sources=(pin,)
            ),
            0,
        )
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Do not discard uncertain evidence",
        )
        await run_crashing_backend(resources, command, "after_recipe_freeze", tmp_path)
        if damage == "staging":
            await resources.repository.commands.run(
                resources.scope.repository_id,
                (
                    "update-ref",
                    f"refs/operations/{command.operation_id}",
                    command.expected_head,
                    "0" * 40,
                ),
            )
        else:
            path: Path = resources.repository.commands.repository_path(
                resources.scope.repository_id
            )
            resolved_path: Path = await asyncio.to_thread(path.resolve)
            resolved_root: Path = await asyncio.to_thread(tmp_path.resolve)
            assert resolved_path.is_relative_to(resolved_root)
            await asyncio.to_thread(path.rename, path.with_suffix(".missing"))
        recovered: OperationView = await resources.service.recover_operation(command.operation_id)
        assert recovered.stage != "completed"
        assert recovered.recovery_status == "reconciliation_required"
        session: AsyncSession
        async with resources.sessions() as session:
            assert (
                await session.get(
                    SourceReservationRow,
                    (resources.scope.workspace_id, command.operation_id, pin.version_id),
                )
                is not None
            )
        if damage == "volume":
            with pytest.raises(ArchitectureFailure):
                await resources.service.provision_workspace()
            assert not await asyncio.to_thread(path.exists)
        with pytest.raises(ArchitectureFailure) as blocked:
            await save_publication_draft(resources, "Cannot write uncertain branch", 1)
        assert blocked.value.code == "reconciliation_required"
