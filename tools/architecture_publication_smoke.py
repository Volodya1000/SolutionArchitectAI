"""Explicit provisioning and publication transcript against the configured real stores."""

import argparse
import asyncio
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI
from pydantic import JsonValue, TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.architecture_dto import (
    ImportDraft,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    TaskBinding,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.git.repository import (
    LocalArchitectureRepository,
)
from solution_architect_ai.persistence.architecture.operation_models import (
    ArchitectureOperationRow,
)


class HttpReceipt(DTO):
    method: str
    path: str
    request: JsonValue
    status_code: int
    response: JsonValue


class PublicationSmokeReport(DTO):
    task_id: UUID
    main_sha: str
    first: PublicationResult
    second: PublicationResult
    receipts: tuple[HttpReceipt, ...]
    refs: str
    git_log: str
    fsck: str
    journal: tuple[JsonValue, ...]


class SmokeClient:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client: httpx.AsyncClient = client
        self.receipts: list[HttpReceipt] = []

    async def call(
        self, method: str, path: str, body: str | None = None, expected: int = 200
    ) -> httpx.Response:
        response: httpx.Response = await self.client.request(
            method, path, content=body, headers={"content-type": "application/json"}
        )
        self.receipts.append(
            HttpReceipt(
                method=method,
                path=path,
                request=TypeAdapter(JsonValue).validate_json(body) if body else None,
                status_code=response.status_code,
                response=TypeAdapter(JsonValue).validate_json(response.content),
            )
        )
        if response.status_code != expected:
            raise RuntimeError(f"{method} {path}: {response.status_code} {response.text}")
        return response


async def exercise_publication(
    client: SmokeClient, codec: ArchitectureCodec, project_id: UUID
) -> tuple[TaskBinding, PublicationResult, PublicationResult]:
    created: httpx.Response = await client.call(
        "POST",
        f"/api/projects/{project_id}/tasks",
        CreateTask(operation_id=uuid4(), title="Publication smoke task").model_dump_json(),
        201,
    )
    binding: TaskBinding = TypeAdapter(TaskBinding).validate_json(created.content)
    draft_url: str = f"/api/tasks/{binding.task_id}/architecture-draft"
    publication_url: str = f"/api/tasks/{binding.task_id}/architecture/publications"
    await client.call(
        "PUT",
        draft_url,
        ImportDraft(
            expected_version=0,
            model_json=codec.encode(ArchitectureModel(binding.workspace_id, "Smoke first")),
        ).model_dump_json(),
    )
    if binding.head_sha is None:
        raise RuntimeError("Task creation did not return a Git HEAD")
    command: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=1,
        expected_head=binding.head_sha,
        reason="Smoke initial publication",
    )
    first: PublicationResult = PublicationResult.model_validate_json(
        (await client.call("POST", publication_url, command.model_dump_json())).content
    )
    await client.call(
        "PUT",
        draft_url,
        ImportDraft(
            expected_version=1,
            model_json=codec.encode(ArchitectureModel(binding.workspace_id, "Smoke second")),
        ).model_dump_json(),
    )
    second: PublicationResult = PublicationResult.model_validate_json(
        (
            await client.call(
                "POST",
                publication_url,
                PublishDraft(
                    operation_id=uuid4(),
                    draft_version=2,
                    expected_head=first.commit_sha,
                    reason="Smoke next publication",
                ).model_dump_json(),
            )
        ).content
    )
    replay: PublicationResult = PublicationResult.model_validate_json(
        (await client.call("POST", publication_url, command.model_dump_json())).content
    )
    if replay != first:
        raise RuntimeError("Completed operation replay did not return its original result")
    await client.call(
        "GET",
        f"/api/tasks/{binding.task_id}/architecture/diff?from={first.commit_sha}&to={second.commit_sha}",
    )
    for artifact in ("A-01", "A-06", "A-07"):
        await client.call(
            "GET",
            f"/api/tasks/{binding.task_id}/architecture/revisions/{first.commit_sha}/artifacts/{artifact}",
        )
    return binding, first, second


async def read_smoke_journal(
    sessions: async_sessionmaker[AsyncSession], binding: TaskBinding
) -> tuple[JsonValue, ...]:
    session: AsyncSession
    async with sessions() as session:
        return tuple(
            TypeAdapter(JsonValue).validate_json(value)
            for value in await session.scalars(
                select(ArchitectureOperationRow.value_json)
                .where(ArchitectureOperationRow.task_id == binding.task_id)
                .order_by(ArchitectureOperationRow.created_at)
            )
        )


async def run_smoke(project_id: UUID, *, provision: bool) -> PublicationSmokeReport:
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local-smoke"
        ) as http,
    ):
        if provision:
            workspace: WorkspacePublicationService = await app.state.dishka_container.get(
                WorkspacePublicationService
            )
            await workspace.provision_project(project_id)
        codec: ArchitectureCodec = await app.state.dishka_container.get(ArchitectureCodec)
        sessions: async_sessionmaker[AsyncSession] = await app.state.dishka_container.get(
            async_sessionmaker[AsyncSession]
        )
        client: SmokeClient = SmokeClient(http)
        binding: TaskBinding
        first: PublicationResult
        second: PublicationResult
        binding, first, second = await exercise_publication(client, codec, project_id)
        repository: LocalArchitectureRepository = await app.state.dishka_container.get(
            LocalArchitectureRepository
        )
        refs: str = (
            await repository.commands.run(binding.repository_id, ("show-ref",))
        ).stdout.decode()
        git_log: str = (
            await repository.commands.run(binding.repository_id, ("log", "--all", "--format=raw"))
        ).stdout.decode()
        fsck: str = (
            await repository.commands.run(binding.repository_id, ("fsck", "--full"))
        ).stdout.decode()
        return PublicationSmokeReport(
            task_id=binding.task_id,
            main_sha=binding.base_main_sha or "",
            first=first,
            second=second,
            receipts=tuple(client.receipts),
            refs=refs,
            git_log=git_log,
            fsck=fsck,
            journal=await read_smoke_journal(sessions, binding),
        )


async def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=UUID, required=True)
    parser.add_argument(
        "--provision",
        action="store_true",
        help="Explicitly provision this server-bound Workspace repository",
    )
    parser.add_argument("--output", type=Path, required=True)
    options: argparse.Namespace = parser.parse_args()
    report: PublicationSmokeReport = await run_smoke(options.project, provision=options.provision)
    output: Path = options.output
    await asyncio.to_thread(output.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(
        output.write_text, report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Publication smoke passed: {report.first.commit_sha} -> {report.second.commit_sha}; {output}"
    )


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
