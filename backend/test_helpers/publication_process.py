"""A real backend process stopped by the parent at a durable publication boundary."""

import asyncio
import os
import shutil
import subprocess  # nosec B404 - Controlled backend lifecycle for integration tests.
import sys
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI
from pydantic import TypeAdapter

from solution_architect_ai.application.models.inbound.publication_models import (
    InitializeArchitecture,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import CreateTask
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.architecture import ScopedArchitectureFactory


class ProcessBarrier:
    def __init__(self, point: str, operation_id: UUID, marker: Path) -> None:
        self.point: str = point
        self.operation_id: UUID = operation_id
        self.marker: Path = marker

    async def reached(self, point: str, operation_id: UUID) -> None:
        if point == self.point and operation_id == self.operation_id:
            await asyncio.to_thread(self.marker.write_text, str(operation_id), encoding="utf-8")
            await asyncio.Event().wait()


async def main() -> None:
    command: PublishDraft | CreateTask | InitializeArchitecture = TypeAdapter(
        PublishDraft | CreateTask | InitializeArchitecture
    ).validate_json(await asyncio.to_thread(Path(sys.argv[2]).read_text, encoding="utf-8"))
    app: FastAPI = create_app(
        publication_observer=ProcessBarrier(sys.argv[1], command.operation_id, Path(sys.argv[3]))
    )
    async with app.router.lifespan_context(app):
        factory: ScopedArchitectureFactory = await app.state.dishka_container.get(
            ScopedArchitectureFactory
        )
        service: ArchitecturePublicationService = await factory.publication_for_task(
            UUID(sys.argv[4])
        )
        if isinstance(command, PublishDraft):
            await service.publish(UUID(sys.argv[4]), command)
        else:
            await service.initialize(
                command.operation_id, command if isinstance(command, CreateTask) else None
            )


def kill_process_tree(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        taskkill: str | None = shutil.which("taskkill")
        if taskkill is None:
            raise RuntimeError("Windows process-tree termination tool is unavailable")
        subprocess.run(
            [taskkill, "/PID", str(process.pid), "/T", "/F"], check=True, capture_output=True
        )  # nosec B603 - Resolved executable and numeric owned PID.
    else:
        process.kill()
    process.wait(timeout=10)


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
