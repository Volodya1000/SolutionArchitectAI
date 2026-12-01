from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import (
    prepare_uninitialized_task,
    publication_resources,
)
from backend.test_helpers.publication_faults import run_crashing_backend
from solution_architect_ai.application.models.inbound.publication_models import OperationView
from solution_architect_ai.application.models.inbound.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_task_and_creation_journal_are_atomic_and_recovery_does_not_hide_ref_advance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        tasks: TaskService = await resources.app.state.dishka_container.get(TaskService)
        command: CreateTask = CreateTask(operation_id=uuid4(), title="Recover task creation")
        assert resources.binding.head_sha is not None
        prepared: TaskBinding = await prepare_uninitialized_task(
            resources.app, resources.binding, command, base_main_sha=resources.binding.head_sha
        )
        session: AsyncSession
        async with resources.sessions() as session:
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (prepared.workspace_id, command.operation_id)
            )
            assert row is not None
            assert row.stage == "prepared"
            assert row.task_id == prepared.task_id
        assert (
            await resources.repository.commands.ref(
                resources.scope.repository_id, prepared.branch_ref or ""
            )
            is None
        )
        await run_crashing_backend(
            resources, command, "after_ref_cas", tmp_path, task_id=prepared.task_id
        )
        external: FrozenCommit = resources.repository.plan_commit(
            resources.scope,
            ArchitectureModel(prepared.workspace_id, "External branch advance"),
            CommitMetadata(
                uuid4(),
                prepared.task_id,
                1,
                resources.binding.head_sha,
                "a" * 64,
                resources.service.actor.id,
                resources.service.actor.name,
                "External advance",
                1,
                "+0000",
            ),
        )
        await resources.repository.write_objects(resources.scope, external)
        await resources.repository.commands.run(
            resources.scope.repository_id,
            (
                "update-ref",
                prepared.branch_ref or "",
                external.planned_sha,
                resources.binding.head_sha,
            ),
        )
        service: ArchitecturePublicationService = await resources.factory.publication_for_task(
            prepared.task_id
        )
        recovered: OperationView = await service.recover_operation(command.operation_id)
        assert isinstance(recovered.result, TaskBinding)
        assert recovered.result.base_main_sha == resources.binding.head_sha
        assert recovered.result.head_sha == resources.binding.head_sha
        assert recovered.recovery_status == "reconciliation_required"
        assert (await tasks.authorize(prepared.task_id)).head_sha == external.planned_sha
        assert (
            await resources.repository.read_head(resources.scope, prepared.branch_ref or "")
            == external.planned_sha
        )
