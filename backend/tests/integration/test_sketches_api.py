import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.applicability_http import ApplicabilityHttpCase, saved_source
from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.sketches import ScriptedSketchAgent, ScriptedSketchProvider, sketch_model
from solution_architect_ai.application.models.inbound.diagram_models import DiagramChoice
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.di import main
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.persistence.models import MessageRow
from solution_architect_ai.persistence.sketches import SketchRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def pinned_sketch_command(
    resources: PublicationResources,
    client: httpx.AsyncClient,
) -> tuple[str, str, dict[str, object], SourcePin]:
    root: str = f"/api/tasks/{resources.binding.task_id}"
    chat: str = (await client.post("/api/chats", json={"title": "Pinned revision"})).json()["id"]
    _version: DocumentVersionView
    pin: SourcePin
    _version, pin = await saved_source(
        ApplicabilityHttpCase(resources, client, UUID(chat)),
        "Source A sends records to Target B",
    )
    await resources.save_model(
        replace(sketch_model(resources.scope.workspace_id), sources=(pin,)), 0
    )
    choice: DiagramChoice = DiagramChoice.model_validate(
        (await client.get(root + "/diagram-sources")).json()[0]
    )
    return (
        root,
        chat,
        {
            "operation_id": str(uuid4()),
            "source": choice.source.model_dump(mode="json"),
            "kind": "data_flow",
            "instruction": "First pinned artifact",
        },
        pin,
    )


def record_pinned_parse_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[UUID, UUID]]:
    calls: list[tuple[UUID, UUID]] = []
    original: Callable[[DocumentService, UUID, UUID], Awaitable[StoredParse]] = (
        DocumentService.get_parse_in_workspace
    )

    async def count_parse(
        documents: DocumentService, version_id: UUID, workspace_id: UUID
    ) -> StoredParse:
        calls.append((version_id, workspace_id))
        return await original(documents, version_id, workspace_id)

    monkeypatch.setattr(DocumentService, "get_parse_in_workspace", count_parse)
    return calls


async def test_revision_reproduces_pinned_document_once_and_historical_reads_stay_fresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent: ScriptedSketchAgent = ScriptedSketchAgent()
    monkeypatch.setattr(main, "SketchProvider", partial(ScriptedSketchProvider, agent))
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        root: str
        chat: str
        command: dict[str, object]
        pin: SourcePin
        root, chat, command, pin = await pinned_sketch_command(resources, client)
        first: httpx.Response = await client.post(f"{root}/chats/{chat}/sketches", json=command)
        assert first.status_code == 201, first.text
        calls: list[tuple[UUID, UUID]] = record_pinned_parse_calls(monkeypatch)
        edited: httpx.Response = await client.post(
            f"{root}/chats/{chat}/sketches",
            json=command
            | {
                "operation_id": str(uuid4()),
                "parent_sketch_id": first.json()["sketch_id"],
                "instruction": "Revised pinned artifact",
            },
        )
        assert edited.status_code == 201, edited.text
        assert calls == [(pin.version_id, resources.scope.workspace_id)]
        calls.clear()
        assert (await client.get(f"{root}/sketches/{first.json()['sketch_id']}")).status_code == 200
        assert calls == [(pin.version_id, resources.scope.workspace_id)]
        assert (await client.get(f"{root}/sketches/{first.json()['sketch_id']}")).status_code == 200
        assert calls == [(pin.version_id, resources.scope.workspace_id)] * 2


async def test_concurrent_sketch_retries_commit_one_message_and_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent: ScriptedSketchAgent = ScriptedSketchAgent()
    monkeypatch.setattr(main, "SketchProvider", partial(ScriptedSketchProvider, agent))
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await resources.save_model(sketch_model(resources.scope.workspace_id), 0)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client:
            root: str = f"/api/tasks/{resources.binding.task_id}"
            chat: str = (
                await client.post("/api/chats", json={"title": "Concurrent retry"})
            ).json()["id"]
            choice: DiagramChoice = DiagramChoice.model_validate(
                (await client.get(root + "/diagram-sources")).json()[0]
            )
            command: dict[str, object] = {
                "operation_id": str(uuid4()),
                "source": choice.source.model_dump(mode="json"),
                "kind": "data_flow",
                "instruction": "Concurrent artifact",
            }
            first: httpx.Response
            second: httpx.Response
            first, second = await asyncio.gather(
                client.post(f"{root}/chats/{chat}/sketches", json=command),
                client.post(f"{root}/chats/{chat}/sketches", json=command),
            )
            assert (first.status_code, second.status_code) == (201, 201)
            assert first.json() == second.json()
            assert (await client.get(f"{root}/chats/{chat}/sketches")).json() == [first.json()]
        session: AsyncSession
        async with resources.sessions() as session:
            assert await session.scalar(select(func.count()).select_from(SketchRow)) == 1
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(MessageRow)
                    .where(MessageRow.chat_id == UUID(chat))
                )
                == 1
            )


async def test_sketch_history_persists_immutable_versions_and_replays_requests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent: ScriptedSketchAgent = ScriptedSketchAgent()
    monkeypatch.setattr(main, "SketchProvider", partial(ScriptedSketchProvider, agent))
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await resources.save_model(sketch_model(resources.scope.workspace_id), 0)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client:
            root: str = f"/api/tasks/{resources.binding.task_id}"
            chat: str = (await client.post("/api/chats", json={"title": "Sketch history"})).json()[
                "id"
            ]
            choice: DiagramChoice = DiagramChoice.model_validate(
                (await client.get(root + "/diagram-sources")).json()[0]
            )
            command: dict[str, object] = {
                "operation_id": str(uuid4()),
                "source": choice.source.model_dump(mode="json"),
                "kind": "data_flow",
                "instruction": "First artifact",
            }
            first: httpx.Response = await client.post(f"{root}/chats/{chat}/sketches", json=command)
            assert first.status_code == 201, first.text
            original: SketchView = SketchView.model_validate(first.json())
            assert original.version == 1
            assert original.parent_sketch_id is None
            await assert_idempotent_command(client, root, chat, command, original, agent)
            edited: httpx.Response = await client.post(
                f"{root}/chats/{chat}/sketches",
                json=command
                | {
                    "operation_id": str(uuid4()),
                    "instruction": "Edited artifact",
                    "parent_sketch_id": str(original.sketch_id),
                },
            )
            assert edited.status_code == 201, edited.text
            revision: SketchView = SketchView.model_validate(edited.json())
            assert (revision.version, revision.parent_sketch_id) == (2, original.sketch_id)
            assert agent.parents == [None, original.graph]
            assert revision.source == original.source
            await assert_saved_sketches(client, root, chat, original, revision)
            await assert_scope_boundaries(client, root, chat, command, original)
            await assert_generation_retry(client, root, chat, command, agent, (original, revision))
            assert (await client.get(root + "/architecture-draft")).json()["version"] == 1
        session: AsyncSession
        async with resources.sessions() as session:
            assert await session.scalar(select(func.count()).select_from(SketchRow)) == 3
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(MessageRow)
                    .where(MessageRow.chat_id == UUID(chat))
                )
                == 3
            )
            with pytest.raises(DBAPIError, match="immutable"):
                await session.execute(
                    update(SketchRow)
                    .where(SketchRow.id == original.sketch_id)
                    .values(svg="tampered")
                )


async def assert_scope_boundaries(
    client: httpx.AsyncClient,
    root: str,
    chat: str,
    command: dict[str, object],
    original: SketchView,
) -> None:
    foreign_chat: str = (await client.post("/api/chats", json={"title": "Other chat"})).json()["id"]
    wrong_parent: httpx.Response = await client.post(
        f"{root}/chats/{foreign_chat}/sketches",
        json=command | {"operation_id": str(uuid4()), "parent_sketch_id": str(original.sketch_id)},
    )
    assert wrong_parent.status_code == 409
    assert wrong_parent.json()["code"] == "sketch_parent_mismatch"
    alterations: tuple[dict[str, object], ...] = (
        {"kind": "intersystem"},
        {"source": {"kind": "draft", "version": 1, "digest": "f" * 64}},
    )
    altered: dict[str, object]
    for altered in alterations:
        wrong_pin: httpx.Response = await client.post(
            f"{root}/chats/{chat}/sketches",
            json=command
            | altered
            | {"operation_id": str(uuid4()), "parent_sketch_id": str(original.sketch_id)},
        )
        assert wrong_pin.status_code == 409
        assert wrong_pin.json()["code"] == "sketch_parent_mismatch"
    foreign: httpx.Response = await client.get(
        f"/api/tasks/{uuid4()}/sketches/{original.sketch_id}"
    )
    assert foreign.status_code == 404


async def assert_generation_retry(
    client: httpx.AsyncClient,
    root: str,
    chat: str,
    command: dict[str, object],
    agent: ScriptedSketchAgent,
    expected_history: tuple[SketchView, ...],
) -> None:
    retry_command: dict[str, object] = command | {
        "operation_id": str(uuid4()),
        "instruction": "Recovered artifact",
    }
    agent.fail = True
    failed: httpx.Response = await client.post(f"{root}/chats/{chat}/sketches", json=retry_command)
    assert failed.status_code == 503
    assert failed.json()["code"] == "sketch_unavailable"
    assert (await client.get(f"{root}/chats/{chat}/sketches")).json() == [
        item.model_dump(mode="json") for item in expected_history
    ]
    agent.fail = False
    recovered: httpx.Response = await client.post(
        f"{root}/chats/{chat}/sketches", json=retry_command
    )
    assert recovered.status_code == 201
    assert recovered.json()["graph"]["title"] == "Recovered artifact"


async def assert_idempotent_command(
    client: httpx.AsyncClient,
    root: str,
    chat: str,
    command: dict[str, object],
    original: SketchView,
    agent: ScriptedSketchAgent,
) -> None:
    replay: httpx.Response = await client.post(f"{root}/chats/{chat}/sketches", json=command)
    assert replay.json() == original.model_dump(mode="json")
    assert len(agent.contexts) == 1
    conflict: httpx.Response = await client.post(
        f"{root}/chats/{chat}/sketches", json=command | {"instruction": "Changed payload"}
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "sketch_operation_conflict"


async def assert_saved_sketches(
    client: httpx.AsyncClient, root: str, chat: str, original: SketchView, revision: SketchView
) -> None:
    history: httpx.Response = await client.get(f"{root}/chats/{chat}/sketches")
    assert history.json() == [original.model_dump(mode="json"), revision.model_dump(mode="json")]
    assert (
        await client.get(f"{root}/sketches/{original.sketch_id}")
    ).json() == original.model_dump(mode="json")
    svg: httpx.Response = await client.get(f"{root}/sketches/{original.sketch_id}/files/svg")
    assert (
        svg.content == b'<svg xmlns="http://www.w3.org/2000/svg"><text>First artifact</text></svg>'
    )
    assert svg.headers["x-content-type-options"] == "nosniff"
    assert (
        await client.get(f"{root}/sketches/{revision.sketch_id}/files/puml")
    ).text == revision.puml
