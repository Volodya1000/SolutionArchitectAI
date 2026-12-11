import os
import xml.etree.ElementTree as ET  # nosec B405: sanitized application SVG
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import TypeAdapter

from backend.test_helpers.architecture_resources import publication_resources
from backend.test_helpers.model_workspace import (
    CALL_NODE,
    CALL_VIEW,
    DATA_NODE,
    DATA_VIEW,
    LOADER,
    reporting_workspace,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramSource,
    DiagramView,
    DraftDiagramSource,
    GitDiagramSource,
    ModelView,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from tools.diagram_demo_model import demo_id, demo_model

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_full_sha_read_is_authorized_to_the_task_without_creating_a_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_PLANTUML__BASE_URL", os.environ["PLANTUML_TEST_URL"])
    seed: ArchitectureModel = demo_model(
        UUID("10000000-0000-4000-8000-000000000004"), DEFAULT_TASK_ID
    )
    async with (
        publication_resources(tmp_path, monkeypatch, seed=seed) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        root: str = f"/api/tasks/{resources.binding.task_id}"
        assert resources.binding.base_main_sha is not None
        source: GitDiagramSource = GitDiagramSource(sha=resources.binding.base_main_sha)
        before: object = (await client.get(root + "/architecture")).json()
        result: ModelView = await read_view(client, root, source, demo_id(6))
        assert result.source == source
        assert result.projection.view_name == "Потоки данных отчётности"
        assert [(entry.object.id, entry.object.name) for entry in result.objects] == [
            (demo_id(1), "Сервис отчётности"),
            (demo_id(2), "Хранилище отчётов"),
        ]
        assert (await client.get(root + "/architecture-draft")).status_code == 404
        assert (await client.get(root + "/architecture")).json() == before
        other: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Другая задача"},
        )
        assert other.status_code == 201, other.text
        denied: httpx.Response = await client.post(
            f"/api/tasks/{other.json()['task_id']}/model-view",
            json={"source": source.model_dump(mode="json"), "view_id": str(demo_id(6))},
        )
        assert denied.status_code == 404


async def read_view(
    client: httpx.AsyncClient, root: str, source: DiagramSource, view_id: UUID
) -> ModelView:
    response: httpx.Response = await client.post(
        root + "/model-view",
        json={"source": source.model_dump(mode="json"), "view_id": str(view_id)},
    )
    assert response.status_code == 200, response.text
    return ModelView.model_validate(response.json())


async def draft_source(client: httpx.AsyncClient, root: str, version: int) -> DiagramSource:
    choices: tuple[DiagramChoice, ...] = tuple(
        DiagramChoice.model_validate(item)
        for item in (await client.get(root + "/diagram-sources")).json()
    )
    return next(
        choice.source
        for choice in choices
        if choice.source.kind == "draft" and choice.source.version == version
    )


async def test_reporting_loader_revisions_occurrence_removal_and_history_are_independent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAA_PLANTUML__BASE_URL", os.environ["PLANTUML_TEST_URL"])
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        model: ArchitectureModel = reporting_workspace(
            resources.scope.workspace_id, resources.binding.task_id
        )
        await resources.save_model(model, 0)
        root: str = f"/api/tasks/{resources.binding.task_id}"
        source: DiagramSource = await draft_source(client, root, 1)
        chat: str = (await client.post("/api/chats", json={"title": "Историческая схема"})).json()[
            "id"
        ]
        response: httpx.Response = await client.post(
            f"{root}/chats/{chat}/diagrams",
            json={
                "operation_id": str(uuid4()),
                "source": source.model_dump(mode="json"),
                "view_id": str(DATA_VIEW),
            },
        )
        assert response.status_code == 201, response.text
        historical: DiagramView = DiagramView.model_validate(response.json())
        old_svg: bytes = (
            await client.get(f"{root}/diagrams/{historical.message_id}/files/svg")
        ).content
        before_chat: object = (await client.get(f"/api/chats/{chat}")).json()
        before_state: object = (await client.get(root + "/architecture")).json()
        data: ModelView = await read_view(client, root, source, DATA_VIEW)
        calls: ModelView = await read_view(client, root, source, CALL_VIEW)
        assert data.projection.puml == historical.projection.puml
        assert data.svg.encode() == old_svg
        assert data.svg_digest == historical.svg_digest
        assert [
            (node.entity_id, node.instance_id)
            for node in data.projection.nodes
            if node.entity_id == LOADER
        ] == [(LOADER, DATA_NODE)]
        assert [
            (node.entity_id, node.instance_id)
            for node in calls.projection.nodes
            if node.entity_id == LOADER
        ] == [(LOADER, CALL_NODE)]
        assert (await client.get(root + "/architecture")).json() == before_state
        assert (await client.get(f"/api/chats/{chat}")).json() == before_chat
        await assert_renamed_views_and_removed_occurrence(client, root, model)
        assert (await read_view(client, root, source, DATA_VIEW)) == data
        assert (
            await client.get(f"{root}/diagrams/{historical.message_id}")
        ).json() == response.json()
        assert (
            await client.get(f"{root}/diagrams/{historical.message_id}/files/svg")
        ).content == old_svg
        assert (
            await client.get(f"{root}/diagrams/{historical.message_id}/files/puml")
        ).text == historical.projection.puml
        assert (await client.get(f"/api/chats/{chat}")).json() == before_chat
        assert (await client.get(root + "/architecture")).json()["binding"][
            "head_sha"
        ] == resources.binding.head_sha


async def assert_renamed_views_and_removed_occurrence(
    client: httpx.AsyncClient, root: str, model: ArchitectureModel
) -> None:
    renamed: httpx.Response = await client.post(
        root + "/architecture-draft/commands",
        json={
            "expected_version": 1,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(LOADER),
                    "name": "Загрузчик новой редакции",
                }
            ],
        },
    )
    assert renamed.status_code == 200, renamed.text
    source: DiagramSource = await draft_source(client, root, 2)
    view_id: UUID
    for view_id in (DATA_VIEW, CALL_VIEW):
        view: ModelView = await read_view(client, root, source, view_id)
        assert [item.object.name for item in view.objects if item.object.id == LOADER] == [
            "Загрузчик новой редакции"
        ]
        assert [node.name for node in view.projection.nodes if node.entity_id == LOADER] == [
            "Загрузчик новой редакции"
        ]
        svg_text: str = " ".join(" ".join(ET.fromstring(view.svg).itertext()).split())  # nosec B314: sanitized application response
        assert "Загрузчик новой редакции" in svg_text
        assert "Загрузчик новой редакции" in view.projection.puml
    original: View = model.views[0]
    removed: View = replace(
        original,
        nodes=tuple(node for node in original.nodes if node.id != DATA_NODE),
        edges=tuple(
            edge
            for edge in original.edges
            if DATA_NODE not in (edge.source_node_id, edge.target_node_id)
        ),
        groups=tuple(
            replace(group, node_ids=tuple(node for node in group.node_ids if node != DATA_NODE))
            for group in original.groups
        ),
    )
    response: httpx.Response = await client.post(
        root + "/architecture-draft/commands",
        json={
            "expected_version": 2,
            "commands": [
                {"kind": "put_view", "view": TypeAdapter(View).dump_python(removed, mode="json")}
            ],
        },
    )
    assert response.status_code == 200, response.text
    source = await draft_source(client, root, 3)
    assert LOADER not in {
        item.object.id for item in (await read_view(client, root, source, DATA_VIEW)).objects
    }
    surviving: ModelView = await read_view(client, root, source, CALL_VIEW)
    assert [
        (usage.view_id, usage.instance_id)
        for item in surviving.objects
        if item.object.id == LOADER
        for usage in item.usages
    ] == [(CALL_VIEW, CALL_NODE)]
    assert (await client.get(root + "/architecture-draft")).json()["version"] == 3


async def test_model_read_rejects_bad_pins_and_does_not_write_on_render_failure(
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
            reporting_workspace(resources.scope.workspace_id, resources.binding.task_id), 0
        )
        root: str = f"/api/tasks/{resources.binding.task_id}"
        source: DiagramSource = await draft_source(client, root, 1)
        before: object = (await client.get(root + "/architecture")).json()
        response: httpx.Response = await client.post(
            root + "/model-view",
            json={"source": source.model_dump(mode="json"), "view_id": str(DATA_VIEW)},
        )
        assert response.status_code == 503
        assert response.json()["code"] == "diagram_renderer_unavailable"
        pin: DiagramSource
        status: int
        code: str
        bad_pins: tuple[tuple[DiagramSource, int, str], ...] = (
            (DraftDiagramSource(version=1, digest="0" * 64), 409, "diagram_digest_mismatch"),
            (GitDiagramSource(sha="f" * 40), 404, "not_found"),
        )
        for pin, status, code in bad_pins:
            response = await client.post(
                root + "/model-view",
                json={"source": pin.model_dump(mode="json"), "view_id": str(DATA_VIEW)},
            )
            assert response.status_code == status, response.text
            assert response.json()["code"] == code
        assert (
            await client.post(
                root + "/model-view",
                json={"source": {"kind": "git", "sha": "f" * 8}, "view_id": str(DATA_VIEW)},
            )
        ).status_code == 422
        response = await client.post(
            root + "/model-view",
            json={"source": source.model_dump(mode="json"), "view_id": str(uuid4())},
        )
        assert response.status_code == 404
        assert response.json()["code"] == "diagram_view_missing"
        assert (await client.get(root + "/architecture")).json() == before
        assert (await client.get(root + "/architecture-draft")).json()["version"] == 1
