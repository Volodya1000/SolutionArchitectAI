from hashlib import sha256
from uuid import UUID

import httpx
import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramSourceIdentity,
    GeneratedDiagram,
)
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from solution_architect_ai.infrastructure.rendering.plantuml_generator import PlantUMLGenerator
from tools.diagram_demo_model import demo_id, demo_model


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
