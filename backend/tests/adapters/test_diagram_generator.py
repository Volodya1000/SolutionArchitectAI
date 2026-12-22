from hashlib import sha256
from uuid import UUID

import httpx
import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.workspace.svg_manifest import (
    svg_matches_manifest,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DraftDiagramSource,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramSourceIdentity,
    GeneratedDiagram,
)
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from solution_architect_ai.infrastructure.rendering.plantuml_generator import PlantUMLGenerator
from solution_architect_ai.infrastructure.rendering.plantuml_projection import project_diagram
from solution_architect_ai.infrastructure.rendering.svg_sanitization import sanitize_svg
from tools.diagram_demo_model import demo_id, demo_model


def test_scoped_components_keep_view_identity_and_link_direction_after_rendering() -> None:
    identity: DiagramSourceIdentity = DiagramSourceIdentity(
        UUID(int=1), DraftDiagramSource(version=1, digest="a" * 64), "Черновик №1", "a" * 64
    )
    projection: PlantUMLProjection = project_diagram(
        demo_model(UUID(int=2), identity.task_id), demo_id(6), "light-v1", identity
    )
    raw: bytes = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        f'<g class="entity" data-qualified-name="scope_{demo_id(1).hex}.n_{demo_id(8).hex}" id="ent0002"><rect/></g>'
        f'<g class="entity" data-qualified-name="n_{demo_id(7).hex}" id="ent0003"><rect/></g>'
        f'<g class="link" data-entity-1="ent0002" data-entity-2="ent0003"><path/><a href="saa:edge:{demo_id(9).hex}"><text>Часы</text></a></g>'
        "</svg>"
    ).encode()
    assert svg_matches_manifest(sanitize_svg(raw).encode(), projection)
    assert not svg_matches_manifest(
        sanitize_svg(raw.replace(b"scope_", b"unknown_")).encode(), projection
    )


def test_svg_completeness_requires_each_instance_uuid_and_its_directed_endpoints() -> None:
    identity: DiagramSourceIdentity = DiagramSourceIdentity(
        UUID(int=1), DraftDiagramSource(version=1, digest="a" * 64), "Черновик №1", "a" * 64
    )
    projection: PlantUMLProjection = project_diagram(
        demo_model(UUID(int=2), identity.task_id), demo_id(6), "light-v1", identity
    )
    svg: bytes = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        f'<g class="entity" id="n_{demo_id(7).hex}"><rect/><text>Сервис</text></g>'
        f'<g class="entity" id="n_{demo_id(8).hex}"><rect/><text>Сервис</text></g>'
        f'<g class="link" id="e_{demo_id(9).hex}" data-entity-1="n_{demo_id(8).hex}" data-entity-2="n_{demo_id(7).hex}"><path/><text>Данные</text></g>'
        "</svg>"
    ).encode()
    assert svg_matches_manifest(svg, projection)
    for broken in (
        svg.replace(f'id="n_{demo_id(7).hex}"'.encode(), b'id="other"'),
        svg.replace(f'id="e_{demo_id(9).hex}"'.encode(), b'id="other"'),
        svg.replace(f'data-entity-1="n_{demo_id(8).hex}"'.encode(), b'data-entity-1="other"'),
        svg.replace(b'class="link"', b'class="entity"'),
        svg.replace(b"<path/>", b""),
        svg.replace(b"</svg>", f'<g id="n_{demo_id(7).hex}"/></svg>'.encode()),
        b"<!DOCTYPE svg><svg/>",
        '<!DOCTYPE svg [<!ENTITY test "expanded">]><svg/>'.encode("utf-16"),
        b"<html/>",
        b"not SVG",
    ):
        assert not svg_matches_manifest(broken, projection)


@pytest.mark.anyio
async def test_generator_owns_source_identity_formats_sanitization_and_digests() -> None:
    task_id: UUID = UUID(int=1)
    identity: DiagramSourceIdentity = DiagramSourceIdentity(
        task_id,
        DraftDiagramSource(version=3, digest="a" * 64),
        "Черновик №3 · aaaaaaaaaaaa",
        "a" * 64,
    )
    requests: list[bytes] = []

    def render(request: httpx.Request) -> httpx.Response:
        requests.append(request.content)
        return httpx.Response(
            200,
            content='<svg xmlns="http://www.w3.org/2000/svg" onload="evil()"><text>Русская подпись</text><script>evil()</script></svg>'.encode(),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(render)) as client:
        generator: PlantUMLGenerator = PlantUMLGenerator(
            PlantUMLRenderer(client, "http://renderer")
        )
        result: GeneratedDiagram = await generator.generate(
            demo_model(UUID(int=2), task_id), demo_id(6), identity, "light-v1"
        )
        assert result == await generator.generate(
            demo_model(UUID(int=2), task_id), demo_id(6), identity, "light-v1"
        )
    assert requests == [result.source_document.data, result.source_document.data]
    assert (result.source_document.file_format, result.source_document.mime_type) == (
        "puml",
        "text/plain; charset=utf-8",
    )
    assert (result.preview.file_format, result.preview.mime_type) == ("svg", "image/svg+xml")
    assert result.source_document.digest == sha256(requests[0]).hexdigest()
    assert result.preview.digest == sha256(result.preview.data).hexdigest()
    assert requests[0].startswith(
        f"@startuml\n' task={task_id} view={demo_id(6)} model_digest={'a' * 64}\n' {identity.revision_label}\n".encode()
    )
    assert requests[0].count(b"@startuml") == 1
    assert result.manifest.nodes[0].entity_id == demo_id(1)
    preview: str = result.preview.data.decode()
    assert "Русская подпись" in preview
    assert f"model_digest={identity.model_digest}" in preview
    assert "revision=Черновик №3" in preview
    assert "onload" not in preview
    assert "script" not in preview


@pytest.mark.anyio
async def test_source_limit_counts_identity_before_any_transport_call() -> None:
    def unexpected(_request: httpx.Request) -> httpx.Response:
        pytest.fail("Oversized source reached the renderer")

    identity: DiagramSourceIdentity = DiagramSourceIdentity(
        UUID(int=1), DraftDiagramSource(version=1, digest="a" * 64), "я" * 50_000, "a" * 64
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected)) as client:
        with pytest.raises(ArchitectureFailure, match="100000 байт"):
            await PlantUMLGenerator(PlantUMLRenderer(client, "http://renderer")).generate(
                demo_model(UUID(int=2), identity.task_id), demo_id(6), identity, "light-v1"
            )
