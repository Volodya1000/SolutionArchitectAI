"""Safely retry staging cleanup for one completed task publication."""

import argparse
import asyncio
from uuid import UUID

from fastapi import FastAPI

from solution_architect_ai.application.models.inbound.publication_models import (
    OperationStage,
    OperationView,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.architecture import ScopedArchitectureFactory


async def cleanup(task_id: UUID, operation_id: UUID) -> None:
    app: FastAPI = create_app()
    try:
        factory: ScopedArchitectureFactory = await app.state.dishka_container.get(
            ScopedArchitectureFactory
        )
        service: ArchitecturePublicationService = await factory.publication_for_task(task_id)
        operation: OperationView = await service.get_operation(operation_id)
        if operation.stage != OperationStage.COMPLETED:
            raise ValueError("Only completed operations may be serviced by this command")
        operation = await service.recover_operation(operation_id)
        print(operation.model_dump_json(indent=2))
    finally:
        await app.state.dishka_container.close()


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=UUID, required=True)
    parser.add_argument("--operation", type=UUID, required=True)
    arguments: argparse.Namespace = parser.parse_args()
    asyncio.run(cleanup(arguments.task, arguments.operation))


if __name__ == "__main__":
    main()
