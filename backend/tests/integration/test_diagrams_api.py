import os
import xml.etree.ElementTree as ET  # nosec B405: only sanitized application SVG
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import publication_resources
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramView,
)
from tools.diagram_demo_model import demo_id, demo_model

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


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
        # A second real render has equivalent SVG elements and identical source.
        again: httpx.Response = await client.post(
            f"{root}/chats/{chat}/diagrams", json={**command, "operation_id": str(uuid4())}
        )
        assert again.status_code == 201, again.text
        assert again.json()["projection"]["puml"] == old.projection.puml
        assert again.json()["svg_digest"] == old.svg_digest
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
