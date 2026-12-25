import asyncio
import os
import re
import xml.etree.ElementTree as ET  # nosec B405: only sanitized application SVG
from collections.abc import Awaitable, Callable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Final, Literal
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from solution_architect_ai.application.internal.architecture.workspace.svg_manifest import (
    svg_matches_manifest,
)
from solution_architect_ai.application.internal.context.chat.chat_context_builder import (
    generation_messages,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatSnapshot
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramView,
    GitDiagramSource,
)
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramArtifact,
    DiagramSourceIdentity,
    GeneratedDiagram,
)
from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskDiagramFactory
from solution_architect_ai.application.services.diagram_service import DiagramService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.rendering.plantuml_generator import PlantUMLGenerator
from solution_architect_ai.persistence.diagrams import DiagramRow
from solution_architect_ai.persistence.models import MessageRow
from tools.diagram_demo_model import demo_id, demo_model

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_legacy_cached_diagram_uses_its_pinned_snapshot_without_rewriting_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_PLANTUML__BASE_URL", os.environ["PLANTUML_TEST_URL"])
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        model: ArchitectureModel = demo_model(
            resources.scope.workspace_id, resources.binding.task_id
        )
        await resources.save_model(model, 0)
        root: str = f"/api/tasks/{resources.binding.task_id}"
        chat: str = (await client.post("/api/chats", json={"title": "История"})).json()["id"]
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "source": (await client.get(root + "/diagram-sources")).json()[0]["source"],
            "view_id": str(demo_id(6)),
        }
        legacy_svg: str = '<svg xmlns="http://www.w3.org/2000/svg"><text>N1: Сервис отчётности</text><text>E1: Данные отчёта</text></svg>'
        generate: Callable[
            [
                PlantUMLGenerator,
                ArchitectureModel,
                UUID,
                DiagramSourceIdentity,
                Literal["light-v1"],
            ],
            Awaitable[GeneratedDiagram],
        ] = PlantUMLGenerator.generate

        async def legacy_generate(
            generator: PlantUMLGenerator,
            model: ArchitectureModel,
            view_id: UUID,
            identity: DiagramSourceIdentity,
            profile: Literal["light-v1"],
        ) -> GeneratedDiagram:
            generated: GeneratedDiagram = await generate(
                generator, model, view_id, identity, profile
            )
            puml: str = re.sub(
                r"\[\[saa:edge:[0-9a-f]+ (.*?)\]\]",
                r"E1: \1",
                generated.source_document.data.decode(),
            ).replace('"Сервис отчётности"', '"N1: Сервис отчётности"')
            return replace(
                generated,
                source_document=DiagramArtifact("puml", "text/plain; charset=utf-8", puml.encode()),
                preview=DiagramArtifact("svg", "image/svg+xml", legacy_svg.encode()),
            )

        with monkeypatch.context() as legacy_renderer:
            legacy_renderer.setattr(PlantUMLGenerator, "generate", legacy_generate)
            legacy: DiagramView = DiagramView.model_validate(
                (await client.post(f"{root}/chats/{chat}/diagrams", json=command)).json()
            )
        await resources.save_model(
            replace(
                model,
                objects=(
                    replace(model.objects[0], name="Переименован в новой редакции"),
                    model.objects[1],
                ),
            ),
            1,
        )
        refreshed: DiagramView = DiagramView.model_validate(
            (await client.get(f"{root}/diagrams/{legacy.message_id}")).json()
        )
        svg: bytes = (await client.get(f"{root}/diagrams/{legacy.message_id}/files/svg")).content
        assert refreshed.source == legacy.source
        assert refreshed.projection.nodes == legacy.projection.nodes
        assert refreshed.projection.edges == legacy.projection.edges
        assert '"Сервис отчётности"' in refreshed.projection.puml
        assert '"N1:' not in refreshed.projection.puml
        assert ": E1:" not in refreshed.projection.puml
        assert refreshed.svg_digest == sha256(svg).hexdigest()
        assert svg_matches_manifest(svg, refreshed.projection)
        assert b">N1:" not in svg
        assert b">E1:" not in svg
        assert (
            await client.get(f"{root}/diagrams/{legacy.message_id}/files/puml")
        ).text == refreshed.projection.puml
        assert (
            await client.post(f"{root}/chats/{chat}/diagrams", json=command)
        ).json() == refreshed.model_dump(mode="json")
        await assert_legacy_row_unchanged(resources, legacy, legacy_svg)


async def assert_legacy_row_unchanged(
    resources: PublicationResources, legacy: DiagramView, legacy_svg: str
) -> None:
    session: AsyncSession
    async with resources.sessions() as session:
        stored: DiagramRow | None = await session.get(DiagramRow, legacy.message_id)
        assert stored is not None
        assert stored.svg == legacy_svg
        assert stored.result_json == legacy.model_dump_json()


@pytest.mark.parametrize("foreign_scope", [False, True])
async def test_base_main_choice_respects_model_task_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, foreign_scope: bool
) -> None:
    monkeypatch.setenv("SAA_PLANTUML__BASE_URL", os.environ["PLANTUML_TEST_URL"])
    seed: ArchitectureModel = demo_model(UUID("10000000-0000-4000-8000-000000000004"), uuid4())
    if not foreign_scope:
        seed = replace(seed, scope=None)
    async with (
        publication_resources(tmp_path, monkeypatch, seed=seed) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        root: str = f"/api/tasks/{resources.binding.task_id}"
        assert (await client.get(root + "/architecture")).json()["published_draft_version"] is None
        assert resources.binding.base_main_sha is not None
        source: GitDiagramSource = GitDiagramSource(sha=resources.binding.base_main_sha)
        choices: list[DiagramChoice] = [
            DiagramChoice.model_validate(value)
            for value in (await client.get(root + "/diagram-sources")).json()
        ]
        views: httpx.Response = await client.post(
            root + "/diagram-views", json=source.model_dump(mode="json")
        )
        if foreign_scope:
            assert choices == []
            assert views.status_code == 404
            assert views.json()["code"] == "diagram_scope_mismatch"
        else:
            assert [choice.source for choice in choices] == [source]
            assert "Базовая редакция main" in choices[0].label
            assert views.status_code == 200
            assert views.json()["views"] == [
                {"id": str(demo_id(6)), "name": "Потоки данных отчётности"},
                {"id": str(demo_id(10)), "name": "Взаимодействия отчётности"},
            ]
            await assert_base_diagram_keeps_historical_label(resources, client, source)
        assert (
            await client.post(root + "/diagram-views", json={"kind": "git", "sha": "f" * 40})
        ).status_code == 404


async def assert_base_diagram_keeps_historical_label(
    resources: PublicationResources, client: httpx.AsyncClient, source: GitDiagramSource
) -> None:
    chat: str = (await client.post("/api/chats", json={"title": "База"})).json()["id"]
    root: str = f"/api/tasks/{resources.binding.task_id}"
    response: httpx.Response = await client.post(
        f"{root}/chats/{chat}/diagrams",
        json={
            "operation_id": str(uuid4()),
            "source": source.model_dump(mode="json"),
            "view_id": str(demo_id(6)),
        },
    )
    assert response.status_code == 201, response.text
    diagram: DiagramView = DiagramView.model_validate(response.json())
    assert diagram.revision_label == f"Публикация · {source.sha}"
    diagram_factory: TaskDiagramFactory = await resources.app.state.dishka_container.get(
        TaskDiagramFactory
    )
    diagram_service: DiagramService = await diagram_factory.for_task(resources.binding.task_id)
    metadata, svg = await diagram_service.get(diagram.message_id)
    assert metadata == diagram
    assert isinstance(svg, bytes)
    assert svg == (await client.get(f"{root}/diagrams/{diagram.message_id}/files/svg")).content


async def test_unavailable_optional_git_base_does_not_hide_saved_drafts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        await resources.save_model(
            demo_model(resources.scope.workspace_id, resources.binding.task_id), 0
        )
        root: str = f"/api/tasks/{resources.binding.task_id}"
        before: list[DiagramChoice] = [
            DiagramChoice.model_validate(value)
            for value in (await client.get(root + "/diagram-sources")).json()
        ]
        saved: DiagramChoice = next(item for item in before if item.source.kind == "draft")
        assert saved.created_at is not None
        assert saved.created_at.utcoffset() is not None
        assert saved.label == "Черновик №1"
        repository_path: Path = resources.repository.commands.repository_path(
            resources.scope.repository_id
        )
        moved: Path = repository_path.with_suffix(".unavailable")
        await asyncio.to_thread(repository_path.rename, moved)
        try:
            response: httpx.Response = await client.get(root + "/diagram-sources")
            assert response.status_code == 200, response.text
            assert response.json() == [
                choice.model_dump(mode="json") for choice in before if choice.source.kind == "draft"
            ]
            assert resources.binding.base_main_sha is not None
            direct: httpx.Response = await client.post(
                root + "/diagram-views",
                json={"kind": "git", "sha": resources.binding.base_main_sha},
            )
            assert direct.json()["code"] == "reconciliation_required"
        finally:
            await asyncio.to_thread(moved.rename, repository_path)


# One cross-store scenario verifies the unchanged publication/read boundaries.
# pylint: disable=too-many-locals
async def test_real_svg_history_rename_publication_and_read_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_PLANTUML__BASE_URL", os.environ["PLANTUML_TEST_URL"])
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        task: str = str(resources.binding.task_id)
        root: str = f"/api/tasks/{task}"
        await resources.save_model(
            demo_model(resources.scope.workspace_id, resources.binding.task_id), 0
        )
        chat: str = (await client.post("/api/chats", json={"title": "Схемы"})).json()["id"]
        choice: DiagramChoice = DiagramChoice.model_validate(
            (await client.get(root + "/diagram-sources")).json()[0]
        )
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "source": choice.source.model_dump(mode="json"),
            "view_id": str(demo_id(6)),
        }
        first: httpx.Response = await client.post(f"{root}/chats/{chat}/diagrams", json=command)
        assert first.status_code == 201, first.text
        old: DiagramView = DiagramView.model_validate(first.json())
        assert (await client.get(f"/api/chats/{chat}")).json()["messages"][0][
            "content"
        ] == f"Проекция модели: {old.revision_label}"
        svg: httpx.Response = await client.get(f"{root}/diagrams/{old.message_id}/files/svg")
        assert svg.status_code == 200
        assert "Сервис отчётности" in " ".join("".join(ET.fromstring(svg.text).itertext()).split())  # nosec B314: sanitized application response
        assert "Данные отчёта" in " ".join("".join(ET.fromstring(svg.text).itertext()).split())  # nosec B314: sanitized application response
        assert "sandbox" in svg.headers["content-security-policy"]
        assert f"task={task}" in svg.text
        assert f"view={demo_id(6)}" in svg.text
        assert f"model_digest={old.model_digest}" in svg.text
        assert "profile=light-v1" in svg.text
        await assert_repeated_render(client, f"{root}/chats/{chat}/diagrams", command, old)
        assert (
            await client.post(f"{root}/chats/{chat}/diagrams", json=command)
        ).json() == first.json()
        edited: httpx.Response = await client.post(
            root + "/architecture-draft/commands",
            json={
                "expected_version": 1,
                "commands": [
                    {
                        "kind": "rename_object",
                        "object_id": str(demo_id(1)),
                        "name": "Сервис новой отчётности",
                    }
                ],
            },
        )
        assert edited.status_code == 200, edited.text
        publication: httpx.Response = await client.post(
            root + "/architecture/publications",
            json={
                "operation_id": str(uuid4()),
                "draft_version": 2,
                "expected_head": resources.binding.head_sha,
                "reason": "Переименование для приёмки",
            },
        )
        assert publication.status_code == 200, publication.text
        sha: str = publication.json()["commit_sha"]
        new: httpx.Response = await client.post(
            f"{root}/chats/{chat}/diagrams",
            json={**command, "operation_id": str(uuid4()), "source": {"kind": "git", "sha": sha}},
        )
        assert new.status_code == 201, new.text
        assert new.json()["projection"]["nodes"][0]["entity_id"] == str(demo_id(1))
        assert new.json()["projection"]["nodes"][0]["name"] == "Сервис новой отчётности"
        assert (await client.get(f"{root}/diagrams/{old.message_id}")).json() == first.json()
        assert (await client.get(f"{root}/diagrams/{old.message_id}/files/svg")).text == svg.text
        puml: httpx.Response = await client.get(f"{root}/diagrams/{old.message_id}/files/puml")
        assert puml.text == old.projection.puml
        assert (await client.get(f"/api/chats/{chat}")).json()["runs"] == []
        status: httpx.Response = await client.get(root + "/architecture")
        assert status.json()["binding"]["head_sha"] == sha
        assert status.json()["published_draft_version"] == 2
        assert (await client.get(root + "/architecture-draft")).json()["version"] == 2
        assert (
            await client.post(root + "/diagram-views", json={"kind": "git", "sha": "f" * 40})
        ).status_code == 404
        assert (
            await client.post(
                root + "/diagram-views", json={"kind": "draft", "version": 1, "digest": "0" * 64}
            )
        ).json()["code"] == "diagram_digest_mismatch"
        other: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Чужая задача"},
        )
        other_root: str = f"/api/tasks/{other.json()['task_id']}"
        assert (
            await client.post(other_root + "/diagram-views", json={"kind": "git", "sha": sha})
        ).status_code == 404
        assert (
            await client.get(f"{other_root}/diagrams/{old.message_id}/files/svg")
        ).status_code == 404
        await assert_diagram_index_ignores_message_text(resources, client, chat, old)

    await assert_diagram_survives_restart(old, svg.text, chat)


async def assert_repeated_render(
    client: httpx.AsyncClient, url: str, command: dict[str, object], old: DiagramView
) -> None:
    # A second real render has equivalent SVG elements and identical source.
    again: httpx.Response = await client.post(url, json={**command, "operation_id": str(uuid4())})
    assert again.status_code == 201, again.text
    assert again.json()["projection"]["puml"] == old.projection.puml
    assert again.json()["svg_digest"] == old.svg_digest


async def assert_diagram_index_ignores_message_text(
    resources: PublicationResources, client: httpx.AsyncClient, chat_id: str, diagram: DiagramView
) -> None:
    session: AsyncSession
    async with resources.sessions() as session, session.begin():
        await session.execute(
            update(MessageRow)
            .where(MessageRow.id == diagram.message_id)
            .values(content="Сохранённая схема: новая подпись")
        )
    snapshot: ChatSnapshot = ChatSnapshot.model_validate(
        (await client.get(f"/api/chats/{chat_id}")).json()
    )
    assert generation_messages(snapshot) == []
    assert sorted(
        (await client.get(f"/api/tasks/{diagram.task_id}/chats/{chat_id}/diagrams")).json()
    ) == sorted(str(message.id) for message in snapshot.messages)


async def assert_diagram_survives_restart(diagram: DiagramView, svg: str, chat_id: str) -> None:
    # Rebuild the whole application/container; no in-memory diagram state survives.
    restarted: FastAPI = create_app()
    root: str = f"/api/tasks/{diagram.task_id}"
    async with (
        restarted.router.lifespan_context(restarted),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restarted), base_url="http://restarted"
        ) as client,
    ):
        assert (
            await client.get(f"{root}/diagrams/{diagram.message_id}")
        ).json() == diagram.model_dump(mode="json")
        assert (await client.get(f"{root}/diagrams/{diagram.message_id}/files/svg")).text == svg
        assert (
            str(diagram.message_id) in (await client.get(f"{root}/chats/{chat_id}/diagrams")).json()
        )


async def test_renderer_failure_saves_no_message_and_invalid_snapshot_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_PLANTUML__BASE_URL", "http://127.0.0.1:1")
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        await resources.save_model(
            demo_model(resources.scope.workspace_id, resources.binding.task_id), 0
        )
        root: str = f"/api/tasks/{resources.binding.task_id}"
        chat: str = (await client.post("/api/chats", json={"title": "Отказ"})).json()["id"]
        source: object = (await client.get(root + "/diagram-sources")).json()[0]["source"]
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "source": source,
            "view_id": str(demo_id(6)),
        }
        failure: httpx.Response = await client.post(f"{root}/chats/{chat}/diagrams", json=command)
        assert failure.status_code == 503
        assert failure.json()["code"] == "diagram_renderer_unavailable"
        assert (await client.get(f"/api/chats/{chat}")).json()["messages"] == []
        missing: httpx.Response = await client.post(
            f"{root}/chats/{chat}/diagrams", json={**command, "view_id": str(uuid4())}
        )
        assert missing.status_code == 404
        await client.put(
            root + "/architecture-draft", json={"expected_version": 1, "model_json": "{"}
        )
        invalid: httpx.Response = await client.post(
            root + "/diagram-views", json={"kind": "draft", "version": 2, "digest": "0" * 64}
        )
        assert invalid.status_code == 409
        assert invalid.json()["code"] == "diagram_invalid_model"
