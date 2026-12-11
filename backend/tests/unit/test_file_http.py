from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final
from unittest.mock import AsyncMock, Mock
from urllib.parse import unquote
from uuid import UUID

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from fastapi import FastAPI

from backend.test_helpers.sketches import sketch_graph
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    SourceContent,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramView,
    DraftDiagramSource,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchKind
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.protocols.inbound.diagram_protocols import TaskDiagramFactory
from solution_architect_ai.application.protocols.inbound.sketch_protocols import TaskSketchFactory
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.diagram_service import DiagramService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.sketch_service import SketchService
from solution_architect_ai.di.main import create_app

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]
IDENTITY: Final[UUID] = UUID(int=1)
SHA: Final[str] = "a" * 40
SVG: Final[bytes] = '<svg xmlns="http://www.w3.org/2000/svg"><text>Отчёт</text></svg>'.encode()
PUML: Final[str] = "@startuml\ntitle Отчёт\n@enduml"
SOURCE: Final[DraftDiagramSource] = DraftDiagramSource(version=1, digest="a" * 64)
METADATA: Final[DocumentVersionView] = DocumentVersionView(
    file_id=IDENTITY,
    version_id=IDENTITY,
    task_id=IDENTITY,
    sha256="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    mime_type="text/markdown",
    size=3,
    original_name="Отчёт 東京.md",
    uploaded_at=datetime(2026, 12, 1, tzinfo=UTC),
    storage_key="source",
)
DOCUMENT_PATHS: Final[tuple[str, ...]] = (
    "/api/document-versions/{version_id}/content",
    "/api/tasks/{task_id}/architecture/revisions/{sha}/sources/{source_id}/content",
    "/api/tasks/{task_id}/architecture-draft/revisions/{version}/sources/{source_id}/content",
)
DIAGRAM_PATHS: Final[tuple[str, ...]] = (
    "/api/tasks/{task_id}/diagrams/{message_id}/files/{file_format}",
    "/api/tasks/{task_id}/sketches/{sketch_id}/files/{file_format}",
)


class FileProvider(Provider):
    def __init__(self) -> None:
        super().__init__()
        self.documents: Mock = Mock(spec=DocumentService)
        self.history: Mock = Mock(spec=ArchitectureHistoryService)
        self.diagrams: Mock = Mock(spec=DiagramService)
        self.sketches: Mock = Mock(spec=SketchService)

    @provide(scope=Scope.APP)
    def document_service(self) -> DocumentService:
        return self.documents

    @provide(scope=Scope.APP)
    def diagram_factory(self) -> TaskDiagramFactory:
        factory: Mock = Mock(spec=TaskDiagramFactory)
        factory.for_task.return_value = self.diagrams
        return factory

    @provide(scope=Scope.APP)
    def sketch_factory(self) -> TaskSketchFactory:
        factory: Mock = Mock(spec=TaskSketchFactory)
        factory.for_task.return_value = self.sketches
        return factory

    @provide(scope=Scope.APP)
    def publication_factory(self) -> TaskArchitecturePublicationFactory:
        factory: Mock = Mock(spec=TaskArchitecturePublicationFactory)
        factory.history_for_task.return_value = self.history
        return factory


@dataclass
class FileHttp:
    client: httpx.AsyncClient
    services: FileProvider


def set_file_results(provider: FileProvider) -> None:
    provider.documents.get_version.return_value = METADATA
    provider.documents.read.return_value = b"abc"
    provider.history.revision_source.return_value = SourceContent(METADATA, b"abc")
    provider.history.draft_source.return_value = SourceContent(METADATA, b"abc")
    provider.diagrams.get.return_value = (
        DiagramView(
            message_id=IDENTITY,
            task_id=IDENTITY,
            source=SOURCE,
            revision_label="Draft",
            model_digest="a" * 64,
            svg_digest="b" * 64,
            projection=PlantUMLProjection(
                view_id=IDENTITY,
                view_name="Отчёт",
                profile="light-v1",
                nodes=(),
                edges=(),
                puml=PUML,
            ),
        ),
        SVG.decode(),
    )
    provider.sketches.get.return_value = (
        SketchView(
            sketch_id=IDENTITY,
            message_id=IDENTITY,
            task_id=IDENTITY,
            chat_id=IDENTITY,
            parent_sketch_id=None,
            version=1,
            source=SOURCE,
            revision_label="Draft",
            model_digest="a" * 64,
            kind=SketchKind.DATA_FLOW,
            instruction="Draw",
            graph=sketch_graph(SketchKind.DATA_FLOW),
            puml=PUML,
            svg_digest="b" * 64,
            created_at=datetime(2026, 12, 1, tzinfo=UTC),
        ),
        SVG,
    )


@pytest.fixture(name="file_http")
async def file_http_fixture() -> AsyncIterator[FileHttp]:
    app: FastAPI = create_app()
    original: AsyncContainer = app.state.dishka_container
    provider: FileProvider = FileProvider()
    set_file_results(provider)
    container: AsyncContainer = make_async_container(provider)
    app.state.dishka_container = container
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield FileHttp(client, provider)
    finally:
        await container.close()
        await original.close()


def file_url(template: str, file_format: str = "svg") -> str:
    return template.format(
        task_id=IDENTITY,
        version_id=IDENTITY,
        sha=SHA,
        source_id=IDENTITY,
        version=1,
        message_id=IDENTITY,
        sketch_id=IDENTITY,
        file_format=file_format,
    )


@pytest.mark.parametrize("template", DOCUMENT_PATHS)
async def test_all_document_routes_use_identical_download_contract(
    file_http: FileHttp, template: str
) -> None:
    response: httpx.Response = await file_http.client.get(file_url(template))

    assert response.status_code == 200
    assert response.content == b"abc"
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.headers["etag"] == f'"{METADATA.sha256}"'
    assert response.headers["content-disposition"].startswith("attachment;")
    assert unquote(response.headers["content-disposition"].split("filename*=UTF-8''")[1]) == (
        "Отчёт 東京.md"
    )
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert len(response.headers.get_list("x-content-type-options")) == 1


@pytest.mark.parametrize("template", DIAGRAM_PATHS)
@pytest.mark.parametrize("file_format", ["svg", "puml"])
@pytest.mark.parametrize("download", [False, True])
async def test_diagram_and_sketch_urls_support_inline_and_attachment(
    file_http: FileHttp, template: str, file_format: str, download: bool
) -> None:
    response: httpx.Response = await file_http.client.get(
        file_url(template, file_format), params={"download": str(download).lower()}
    )

    assert response.status_code == 200
    assert response.content == (SVG if file_format == "svg" else PUML.encode())
    assert response.headers["content-type"] == (
        "image/svg+xml" if file_format == "svg" else "text/plain; charset=utf-8"
    )
    assert response.headers["content-disposition"].startswith(
        "attachment;" if download else "inline;"
    )
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]
    assert "allow-scripts" not in response.headers["content-security-policy"]
    assert "allow-same-origin" not in response.headers["content-security-policy"]


@pytest.mark.parametrize("template", DIAGRAM_PATHS)
async def test_default_file_disposition_and_invalid_formats_remain_compatible(
    file_http: FileHttp, template: str
) -> None:
    inline: httpx.Response = await file_http.client.get(file_url(template))
    invalid: httpx.Response = await file_http.client.get(file_url(template, "html"))

    assert inline.status_code == 200
    assert inline.headers["content-disposition"].startswith("inline;")
    assert invalid.status_code == 422
    assert invalid.headers["cache-control"] == "private, no-store"


async def test_files_do_not_bypass_authorization_or_return_conditional_cached_content(
    file_http: FileHttp,
) -> None:
    url: str = file_url(DOCUMENT_PATHS[0])
    conditional: httpx.Response = await file_http.client.get(
        url, headers={"If-None-Match": f'"{METADATA.sha256}"'}
    )
    file_http.services.documents.get_version.side_effect = Missing("document")
    missing: httpx.Response = await file_http.client.get(url)

    assert conditional.status_code == 200
    assert conditional.content == b"abc"
    assert missing.status_code == 404
    assert missing.json() == {"code": "not_found"}
    assert missing.headers["cache-control"] == "private, no-store"
    assert "etag" not in missing.headers
    file_http.services.documents.read.assert_awaited_once_with(IDENTITY)


@pytest.mark.parametrize(
    ("resource", "filename"),
    [("model-data", "data.html"), ("model-interactions", "interactions.html")],
)
async def test_html_export_is_a_sandboxed_download_with_a_binary_openapi_contract(
    file_http: FileHttp, resource: str, filename: str
) -> None:
    markup: str = "<!DOCTYPE html><html><body>Каталог данных</body></html>"
    export: AsyncMock = (
        file_http.services.diagrams.export_data
        if resource == "model-data"
        else file_http.services.diagrams.export_interactions
    )
    export.return_value = markup
    response: httpx.Response = await file_http.client.post(
        f"/api/tasks/{IDENTITY}/{resource}/export", json=SOURCE.model_dump(mode="json")
    )
    schema: httpx.Response = await file_http.client.get("/openapi.json")
    content: dict[str, object] = schema.json()["paths"][
        f"/api/tasks/{{task_id}}/{resource}/export"
    ]["post"]["responses"]["200"]["content"]

    assert response.status_code == 200
    assert response.content == markup.encode()
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["content-disposition"] == (
        f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename}"
    )
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "etag" not in response.headers
    assert content == {"text/html": {"schema": {"type": "string", "format": "binary"}}}
    export.assert_awaited_once_with(SOURCE)


@pytest.mark.parametrize(
    ("template", "file_format"),
    [(path, "svg") for path in DOCUMENT_PATHS]
    + [(path, file_format) for path in DIAGRAM_PATHS for file_format in ("svg", "puml")],
)
async def test_openapi_file_contract_matches_real_response(
    file_http: FileHttp, template: str, file_format: str
) -> None:
    schema: httpx.Response = await file_http.client.get("/openapi.json")
    # Source endpoints share a path with metadata/parsed JSON representations.
    schema_path: str = (
        template.replace("/content", "/{part}") if "/sources/" in template else template
    )
    specification: dict[str, object] = schema.json()["paths"][schema_path]["get"]["responses"][
        "200"
    ]
    response: httpx.Response = await file_http.client.get(file_url(template, file_format))
    content: object = specification["content"]
    headers: object = specification["headers"]

    assert isinstance(content, dict)
    assert isinstance(headers, dict)
    assert content[response.headers["content-type"].split(";")[0]] == {
        "schema": {"type": "string", "format": "binary"}
    }
    assert set(headers) == {
        name
        for name in (
            "Cache-Control",
            "X-Content-Type-Options",
            "Content-Disposition",
            "Content-Security-Policy",
            "ETag",
        )
        if name.lower() in response.headers
    }
    if "/sources/" in template:
        assert "application/json" in content
