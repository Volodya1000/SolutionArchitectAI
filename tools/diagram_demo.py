"""Explicit, reproducible stage 5 setup through existing draft/publication operations."""

import argparse
import asyncio
from typing import Final
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI
from pydantic import TypeAdapter

from solution_architect_ai.application.models.inbound.architecture_dto import (
    ImportDraft,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from tools.diagram_demo_model import demo_id, demo_model

TASK_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")
PROJECT_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000001")


async def checked(
    client: httpx.AsyncClient, method: str, path: str, body: object
) -> httpx.Response:
    response: httpx.Response = await client.request(method, path, json=body)
    response.raise_for_status()
    return response


async def prepare(
    client: httpx.AsyncClient, workspace: WorkspacePublicationService, codec: ArchitectureCodec
) -> None:
    current: httpx.Response = await client.get(f"/api/tasks/{TASK_ID}/architecture-draft")
    if current.status_code != 404:
        raise RuntimeError(
            "Demo prepare requires an empty task; existing drafts are never replaced"
        )
    await workspace.provision_project(PROJECT_ID)
    initialized: httpx.Response = await checked(
        client,
        "POST",
        f"/api/tasks/{TASK_ID}/architecture/initialize",
        {"operation_id": str(uuid4())},
    )
    binding: TaskBinding = TypeAdapter(TaskBinding).validate_json(initialized.content)
    await checked(
        client,
        "PUT",
        f"/api/tasks/{TASK_ID}/architecture-draft",
        ImportDraft(
            expected_version=0,
            model_json=codec.encode(demo_model(binding.workspace_id, TASK_ID)),
        ).model_dump(mode="json"),
    )
    published: httpx.Response = await checked(
        client,
        "POST",
        f"/api/tasks/{TASK_ID}/architecture/publications",
        {
            "operation_id": str(uuid4()),
            "draft_version": 1,
            "expected_head": binding.head_sha,
            "reason": "Первая редакция демонстрации PlantUML",
        },
    )
    chat: ChatView = ChatView.model_validate_json(
        (await checked(client, "POST", "/api/chats", {"title": "Демонстрация PlantUML"})).content
    )
    print(f"Откройте /chats/{chat.id}")
    print(
        f"Первая публикация: {PublicationResult.model_validate_json(published.content).commit_sha}"
    )
    print(f"Общий компонент: {demo_id(1)}")


async def rename(client: httpx.AsyncClient) -> None:
    root: str = f"/api/tasks/{TASK_ID}"
    draft: httpx.Response = await client.get(root + "/architecture-draft")
    draft.raise_for_status()
    version: int = draft.json()["version"]
    status: httpx.Response = await client.get(root + "/architecture")
    status.raise_for_status()
    await checked(
        client,
        "POST",
        root + "/architecture-draft/commands",
        {
            "expected_version": version,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(demo_id(1)),
                    "name": "Сервис новой отчётности",
                }
            ],
        },
    )
    result: httpx.Response = await checked(
        client,
        "POST",
        root + "/architecture/publications",
        {
            "operation_id": str(uuid4()),
            "draft_version": version + 1,
            "expected_head": status.json()["binding"]["head_sha"],
            "reason": "Переименование общего компонента в демонстрации",
        },
    )
    print(f"Новая публикация: {PublicationResult.model_validate_json(result.content).commit_sha}")
    print(f"ID компонента сохранён: {demo_id(1)}")


async def run(action: str) -> None:
    app: FastAPI = create_app()
    try:
        client: httpx.AsyncClient
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://demo"
        ) as client:
            if action == "prepare":
                workspace: WorkspacePublicationService = await app.state.dishka_container.get(
                    WorkspacePublicationService
                )
                codec: ArchitectureCodec = await app.state.dishka_container.get(ArchitectureCodec)
                await prepare(client, workspace, codec)
            else:
                await rename(client)
    finally:
        await app.state.dishka_container.close()


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "rename"))
    args: argparse.Namespace = parser.parse_args()
    asyncio.run(run(args.action))


if __name__ == "__main__":
    main()
