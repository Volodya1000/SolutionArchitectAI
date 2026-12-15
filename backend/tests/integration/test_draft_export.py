from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4
from zipfile import ZipFile

import httpx
import pytest

from backend.test_helpers.architecture_resources import publication_resources
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.export_models import ExportPreview
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from tools.diagram_demo_model import demo_id, demo_model

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
FILES: Final[tuple[str, ...]] = (
    "A-01.html",
    "A-02.html",
    "A-03.svg",
    "A-03.puml",
    "A-04.html",
    "A-05.svg",
    "A-05.puml",
    "A-06.json",
    "A-07.html",
)


def rendered_demo(puml: str) -> bytes:
    source: UUID
    target: UUID
    edge: UUID
    source, target, edge = (
        (demo_id(8), demo_id(7), demo_id(9))
        if str(demo_id(6)) in puml
        else (demo_id(11), demo_id(12), demo_id(13))
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" onload="evil()">'
        '<script>evil()</script><image href="https://example.org"/>'
        f'<g class="entity" id="ent1" data-qualified-name="n_{source.hex}"><rect/><text>Сервис</text></g>'
        f'<g class="entity" id="ent2" data-qualified-name="n_{target.hex}"><rect/><text>Сервис</text></g>'
        '<g class="link" id="lnk3" data-entity-1="ent1" data-entity-2="ent2"><path/>'
        f'<a href="saa:edge:{edge.hex}"><text>Данные</text></a></g></svg>'
    ).encode()


async def test_export_freezes_before_render_and_reuses_bytes_for_individual_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        model: ArchitectureModel = demo_model(
            resources.scope.workspace_id, resources.binding.task_id
        )
        unsafe: str = '../<script>alert("x")</script>!include https://example.org'
        model = replace(
            model, name=unsafe, objects=(replace(model.objects[0], name=unsafe), model.objects[1])
        )
        stored: DraftView = await resources.save_model(model, 0)
        assert stored.canonical_json
        canonical: bytes = stored.canonical_json.encode()
        root: str = f"/api/tasks/{resources.binding.task_id}/draft-export/"
        source: dict[str, object] = {
            "kind": "draft",
            "version": 1,
            "digest": sha256(canonical).hexdigest(),
        }
        preview: ExportPreview = ExportPreview.model_validate(
            (await client.post(root + "preview", json=source)).json()
        )
        pin: dict[str, object] = preview.pin.model_dump(mode="json")
        renders: list[str] = []

        async def render(_renderer: PlantUMLRenderer, puml: str) -> bytes:
            if not renders:
                updated: DraftView = await resources.save_model(
                    replace(model, name="Later revision"), 1
                )
                assert updated.version == 2
            renders.append(puml)
            return rendered_demo(puml)

        monkeypatch.setattr(PlantUMLRenderer, "render", render)
        result: httpx.Response = await client.post(root + "draft.zip", json=pin)
        assert result.status_code == 200, result.text
        assert result.headers["content-type"] == "application/zip"
        assert len(renders) == 2
        assert all("!include" not in puml and "https://" not in puml for puml in renders)
        await assert_downloads(client, root, pin, model, result.content, canonical)
        await assert_rejections(client, root, pin, source, monkeypatch)


async def assert_downloads(
    client: httpx.AsyncClient,
    root: str,
    pin: dict[str, object],
    model: ArchitectureModel,
    data: bytes,
    canonical: bytes,
) -> None:
    with ZipFile(BytesIO(data)) as archive:
        assert sorted(archive.namelist()) == sorted((*FILES, "index.html", "manifest.json"))
        assert archive.read("A-06.json") == canonical
        assert b"&lt;script&gt;" in archive.read("index.html")
        assert "Проверки не запускались" in archive.read("A-07.html").decode()
        for file in FILES:
            response: httpx.Response = await client.post(root + file, json=pin)
            assert response.status_code == 200
            assert response.content == archive.read(file)
            assert b"Later revision" not in response.content
            if file.endswith(".svg"):
                assert b"evil" not in response.content
                assert b"https:" not in response.content
                assert b">N1:" not in response.content
                assert b">E1:" not in response.content
                assert response.content.count(b'class="entity"') == 2
                assert response.content.count(b'class="link"') == 1
            if file.endswith(".puml"):
                assert str(model.objects[0].id).encode() in response.content
                assert str(model.objects[1].id).encode() in response.content
                assert b'"N1:' not in response.content
                assert b": E1:" not in response.content


async def assert_rejections(
    client: httpx.AsyncClient,
    root: str,
    pin: dict[str, object],
    source: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (await client.post(root + "preview", json=source | {"version": 9})).status_code == 404
    assert (
        await client.post(root + "preview", json=source | {"digest": "b" * 64})
    ).status_code == 409
    assert (
        await client.post(root + "A-06.json", json=pin | {"journal_digest": "0" * 64})
    ).status_code == 409
    assert (await client.post(root + "malicious.html", json=pin)).status_code == 422
    for filename in ("draft.zip", "A-06.json"):
        assert (
            await client.post(f"/api/tasks/{uuid4()}/draft-export/" + filename, json=pin)
        ).status_code == 404
        assert (
            await client.post(root + filename, json=pin | {"task_id": str(uuid4())})
        ).status_code == 404

    async def broken(_renderer: PlantUMLRenderer, _puml: str) -> bytes:
        return b"not SVG"

    monkeypatch.setattr(PlantUMLRenderer, "render", broken)
    failed: httpx.Response = await client.post(root + "draft.zip", json=pin)
    assert failed.status_code == 503
    assert failed.json()["code"] == "diagram_renderer_invalid"
    assert "content-disposition" not in failed.headers
