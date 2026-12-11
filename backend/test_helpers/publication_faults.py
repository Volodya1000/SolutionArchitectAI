import asyncio
import subprocess  # nosec B404 - Actual backend process, no shell.
import sys
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI

from backend.test_helpers.architecture_resources import PublicationResources
from backend.test_helpers.publication_process import kill_process_tree
from solution_architect_ai.application.models.inbound.publication_models import (
    InitializeArchitecture,
    OperationView,
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import CreateTask
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.architecture import ScopedArchitectureFactory
from solution_architect_ai.infrastructure.workers.architecture_recovery_worker import (
    ArchitectureRecoveryWorker,
)


async def kill_at_marker(process: subprocess.Popen[bytes], marker: Path) -> None:
    try:
        async with asyncio.timeout(30):
            while not await asyncio.to_thread(marker.exists):
                assert process.poll() is None, (
                    "Backend exited before reaching the requested boundary"
                )
                await asyncio.sleep(0.05)
    finally:
        if process.poll() is None:
            await asyncio.to_thread(kill_process_tree, process)


async def run_crashing_backend(
    resources: PublicationResources,
    command: PublishDraft | CreateTask | InitializeArchitecture,
    point: str,
    tmp_path: Path,
    *,
    task_id: UUID | None = None,
) -> None:
    recovery: ArchitectureRecoveryWorker = await resources.app.state.dishka_container.get(
        ArchitectureRecoveryWorker
    )
    recovery.stopping.set()
    command_file: Path = tmp_path / "command.json"
    marker: Path = tmp_path / "boundary"
    await asyncio.to_thread(command_file.write_text, command.model_dump_json(), encoding="utf-8")
    with (tmp_path / "child.log").open("wb") as log:
        process: subprocess.Popen[bytes] = await asyncio.to_thread(
            subprocess.Popen,  # nosec B603 - Fixed Python module and test-owned arguments.
            [
                sys.executable,
                "-m",
                "backend.test_helpers.publication_process",
                point,
                str(command_file),
                str(marker),
                str(task_id or resources.binding.task_id),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        with process:
            await kill_at_marker(process, marker)


async def restart_publication(
    resources: PublicationResources, command: PublishDraft
) -> PublicationResult:
    restarted: FastAPI = create_app()
    async with restarted.router.lifespan_context(restarted):
        factory: ScopedArchitectureFactory = await restarted.state.dishka_container.get(
            ScopedArchitectureFactory
        )
        service: ArchitecturePublicationService = await factory.publication_for_task(
            resources.binding.task_id
        )
        operation: OperationView = await service.get_operation(command.operation_id)
        assert operation.stage == "completed"
        published: PublicationResult = await service.publish(resources.binding.task_id, command)
        assert (await service.publish(resources.binding.task_id, command)) == published
    return published
