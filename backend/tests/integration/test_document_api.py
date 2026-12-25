import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, from_context, make_async_container
from dishka.dependency_source import CompositeDependencySource
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from backend.test_helpers.sql_store_setup import (
    SqlStoreSetup,
    chat_store_setup,
    document_store_setup,
)
from solution_architect_ai.application.errors.chat_errors import ChatError
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.internal.documents.document_identity import PARSED_DOCUMENT
from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatSnapshot,
    ChatView,
    StartRun,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    DocumentView,
    UploadOperationView,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import ChatStore
from solution_architect_ai.application.protocols.outbound.document_protocols import DocumentStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.infrastructure.storage.local_files_storage import LocalFileStorage
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.presentation.api import create_http_app
from solution_architect_ai.presentation.api_models import DocumentErrorView
from solution_architect_ai.presentation.error_handlers import chat_error, document_error

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
VERSIONS: Final[TypeAdapter[list[DocumentVersionView]]] = TypeAdapter(list[DocumentVersionView])
DOCUMENTS: Final[TypeAdapter[list[DocumentView]]] = TypeAdapter(list[DocumentView])


class ServiceProvider(Provider):
    service: CompositeDependencySource = from_context(DocumentService, scope=Scope.APP)


@pytest.fixture(name="client")
async def document_client(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, AsyncEngine]]:
    assert os.environ.get("SAA_DATABASE__DATABASE", "").endswith("_test")
    infrastructure: AsyncContainer = make_async_container(
        AppProvider(), context={Settings: bootstrap()}
    )
    stack: AsyncExitStack
    async with AsyncExitStack() as stack:
        stack.push_async_callback(infrastructure.close)
        engine: AsyncEngine = await infrastructure.get(AsyncEngine)
        sessions: async_sessionmaker[AsyncSession] = async_sessionmaker[AsyncSession](
            engine, expire_on_commit=False
        )
        stores: StoreContext[DocumentStore] = document_store_setup(sessions)
        service: DocumentService = DocumentService(
            stores, LocalFileStorage(tmp_path, max_bytes=4096), DocumentParser()
        )
        container: AsyncContainer = make_async_container(
            ServiceProvider(), context={DocumentService: service}
        )
        stack.push_async_callback(container.close)
        app: FastAPI = create_http_app()
        app.add_exception_handler(DocumentFailure, document_error)
        app.add_exception_handler(ChatError, chat_error)
        setup_dishka(container, app)
        http: httpx.AsyncClient
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            yield http, engine


async def new_document(http: httpx.AsyncClient) -> DocumentVersionView:
    response: httpx.Response = await http.post(
        "/api/documents",
        params={"operation_id": str(uuid4()), "filename": "brd.md"},
        content=b"# BRD\nThe system shall retain data.",
        headers={"Content-Type": "text/markdown"},
    )
    assert response.status_code == 201
    return DocumentVersionView.model_validate_json(response.content, strict=True)


async def archive_card(http: httpx.AsyncClient, file_id: UUID) -> DocumentView:
    response: httpx.Response = await http.get("/api/documents?include_archived=true")
    cards: list[DocumentView] = DOCUMENTS.validate_json(response.content, strict=True)
    return next(card for card in cards if card.file_id == file_id)


async def upload_same_contents(http: httpx.AsyncClient, file_id: UUID) -> httpx.Response:
    return await http.post(
        f"/api/documents/{file_id}/versions",
        params={"operation_id": str(uuid4()), "filename": "brd-v2.md"},
        content=b"# BRD\nThe system shall retain data.",
        headers={"Content-Type": "text/markdown"},
    )


async def test_archive_restores_a_document_without_overwriting_its_individual_version_choices(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    http: httpx.AsyncClient = client[0]
    first: DocumentVersionView = await new_document(http)
    second: DocumentVersionView = DocumentVersionView.model_validate_json(
        (await upload_same_contents(http, first.file_id)).content, strict=True
    )
    root: str = f"/api/documents/{first.file_id}"
    specific: str = f"{root}/versions/{second.version_id}/archive"
    assert (await http.put(specific, json={"archived": True})).status_code == 200
    active: DocumentView = await archive_card(http, first.file_id)
    assert active.latest_version == first
    assert active.archived_at is None
    assert active.archived_version_ids == [second.version_id]
    assert (await http.put(f"{root}/archive", json={"archived": True})).status_code == 200
    archived: DocumentView = await archive_card(http, first.file_id)
    assert archived.archived_at is not None
    assert archived.latest_version is None
    assert set(archived.archived_version_ids) == {first.version_id, second.version_id}
    assert (await http.get("/api/documents")).json() == []
    assert (await http.put(f"{root}/archive", json={"archived": True})).status_code == 200
    assert await archive_card(http, first.file_id) == archived
    assert (await upload_same_contents(http, first.file_id)).status_code == 409
    assert (await http.put(specific, json={"archived": False})).status_code == 409
    history: httpx.Response = await http.get(f"{root}/versions")
    assert VERSIONS.validate_json(history.content, strict=True) == [second, first]
    assert (await http.put(f"{root}/archive", json={"archived": False})).status_code == 200
    assert await archive_card(http, first.file_id) == active
    assert (await http.put(specific, json={"archived": False})).status_code == 200
    assert (await archive_card(http, first.file_id)).latest_version == second
    assert (await upload_same_contents(http, first.file_id)).status_code == 201
    assert len((await http.get(f"{root}/versions")).json()) == 3


async def test_version_archive_rejects_a_different_document_and_preserves_last_source(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    http: httpx.AsyncClient = client[0]
    version: DocumentVersionView = await new_document(http)
    other: DocumentVersionView = await new_document(http)
    path: str = f"/api/documents/{version.file_id}/versions"
    bad_path: str = f"{path}/{other.version_id}/archive"
    assert (await http.put(bad_path, json={"archived": True})).status_code == 404
    assert (await archive_card(http, other.file_id)).latest_version == other
    specific: str = f"{path}/{version.version_id}/archive"
    assert (await http.put(specific, json={"archived": "true"})).status_code == 422
    assert (await http.put(specific, json={"archived": True})).status_code == 200
    card: DocumentView = await archive_card(http, version.file_id)
    assert card.archived_at is None
    assert card.latest_version is None
    assert card.archived_version_ids == [version.version_id]
    assert (await http.put(specific, json={"archived": False})).status_code == 200
    assert (await archive_card(http, version.file_id)).latest_version == version


async def test_document_browser_contract_includes_versioned_parse_and_download(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    http: httpx.AsyncClient = client[0]
    version: DocumentVersionView = await new_document(http)
    documents: httpx.Response = await http.get("/api/documents")
    assert version.file_id in {
        item.file_id for item in DOCUMENTS.validate_json(documents.content, strict=True)
    }
    history: httpx.Response = await http.get(f"/api/documents/{version.file_id}/versions")
    assert VERSIONS.validate_json(history.content, strict=True) == [version]
    metadata: httpx.Response = await http.get(f"/api/document-versions/{version.version_id}")
    assert DocumentVersionView.model_validate_json(metadata.content, strict=True) == version
    raw: httpx.Response = await http.get(f"/api/document-versions/{version.version_id}/content")
    assert raw.content == b"# BRD\nThe system shall retain data."
    assert raw.headers["etag"] == f'"{version.sha256}"'
    assert raw.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in raw.headers["content-disposition"]
    response: httpx.Response = await http.get(f"/api/document-versions/{version.version_id}/parsed")
    parsed: ParsedDocument = PARSED_DOCUMENT.validate_json(response.content, strict=True)
    assert parsed.version_id == version.version_id
    assert parsed.fragments[-1].text == "The system shall retain data."


async def test_explicit_new_revision_and_operation_are_idempotent(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    http: httpx.AsyncClient = client[0]
    original: DocumentVersionView = await new_document(http)
    operation_id: UUID = uuid4()
    url: str = f"/api/documents/{original.file_id}/versions"
    params: dict[str, str] = {"operation_id": str(operation_id), "filename": "changed.txt"}
    response: httpx.Response = await http.post(
        url, params=params, content=b"Changed content", headers={"Content-Type": "text/plain"}
    )
    assert response.status_code == 201
    version: DocumentVersionView = DocumentVersionView.model_validate_json(
        response.content, strict=True
    )
    replay: httpx.Response = await http.post(
        url, params=params, content=b"Changed content", headers={"Content-Type": "text/plain"}
    )
    assert DocumentVersionView.model_validate_json(replay.content, strict=True) == version
    operation: httpx.Response = await http.get(f"/api/document-uploads/{operation_id}")
    assert (
        UploadOperationView.model_validate_json(operation.content, strict=True).version == version
    )
    assert (await http.post("/api/document-uploads/recover")).status_code == 200
    assert (
        await http.get(f"/api/document-versions/{original.version_id}/content")
    ).content == b"# BRD\nThe system shall retain data."
    conflict: httpx.Response = await http.post(
        url, params=params, content=b"Changed again", headers={"Content-Type": "text/plain"}
    )
    assert conflict.status_code == 409


async def test_upload_exceeding_storage_limit_returns_typed_error(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    response: httpx.Response = await client[0].post(
        "/api/documents",
        params={"operation_id": str(uuid4()), "filename": "brd.txt"},
        headers={"Content-Type": "text/plain"},
        content=b"x" * 4097,
    )
    assert response.status_code == 413
    error: DocumentErrorView = DocumentErrorView.model_validate_json(response.content, strict=True)
    assert error.code == "document_too_large"


async def test_unknown_document_resources_return_not_found(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    http: httpx.AsyncClient = client[0]
    assert (await http.get(f"/api/document-versions/{uuid4()}")).status_code == 404
    assert (await http.get(f"/api/documents/{uuid4()}/versions")).status_code == 404
    assert (await http.get(f"/api/document-uploads/{uuid4()}")).status_code == 404


async def test_message_pin_keeps_exact_old_version(
    client: tuple[httpx.AsyncClient, AsyncEngine],
) -> None:
    http: httpx.AsyncClient = client[0]
    sessions: async_sessionmaker[AsyncSession] = async_sessionmaker[AsyncSession](
        client[1], expire_on_commit=False
    )
    stores: SqlStoreSetup[SqlAlchemyStore] = chat_store_setup(sessions)
    store: ChatStore
    async with stores.open() as store:
        chat: ChatView = await store.create_chat("Pinned source")
        await store.start(
            chat.id, StartRun(command_id=uuid4(), content="Reference"), "fake", "test"
        )
        snapshot: ChatSnapshot = await store.queries.snapshot(chat.id)
    message_id: UUID = snapshot.messages[0].id
    version: DocumentVersionView = await new_document(http)
    attached: httpx.Response = await http.post(
        f"/api/messages/{message_id}/document-versions",
        json={"version_id": str(version.version_id)},
    )
    assert attached.status_code == 200
    repeated: httpx.Response = await http.post(
        f"/api/messages/{message_id}/document-versions",
        json={"version_id": str(version.version_id)},
    )
    assert repeated.status_code == 200
    pins: httpx.Response = await http.get(f"/api/messages/{message_id}/document-versions")
    assert VERSIONS.validate_json(pins.content, strict=True) == [version]
    assert (await http.get(f"/api/messages/{uuid4()}/document-versions")).status_code == 404
    assert (
        await http.post(
            f"/api/messages/{uuid4()}/document-versions",
            json={"version_id": str(version.version_id)},
        )
    ).status_code == 404
