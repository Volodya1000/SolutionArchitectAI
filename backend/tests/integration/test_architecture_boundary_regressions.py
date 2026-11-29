import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from dishka import AsyncContainer
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_pin_boundaries import (
    changed_inline_pin,
    pinned_boundary_model,
)
from backend.test_helpers.postgres_isolation import isolated_test_database
from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.application.models.document_dto import DocumentVersionView
from solution_architect_ai.application.models.task_models import RepositoryScope
from solution_architect_ai.application.services.document_identity import parse_digest
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.source_pin_service import SourcePinService
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.persistence.architecture.codec import encode_model
from solution_architect_ai.persistence.models import (
    ProjectRow,
    WorkspaceRepositoryRow,
    WorkspaceRow,
)
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.presentation.document_routes import document_error

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
PROJECT: Final[UUID] = UUID("10000000-0000-4000-8000-000000000001")
DRAFT_URL: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"


@dataclass(frozen=True)
class BoundaryResources:
    app: FastAPI
    client: httpx.AsyncClient
    storage_root: Path


@pytest.fixture(name="resources")
async def boundary_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[BoundaryResources]:
    monkeypatch.setenv("SAA_MODE", "test")
    monkeypatch.setenv("SAA_LOCAL_ACTOR__WORKSPACE_ID", str(WORKSPACE))
    monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path))
    database: str
    async with isolated_test_database(bootstrap().database) as database:
        monkeypatch.setenv("SAA_DATABASE__DATABASE", database)
        app: FastAPI = create_app()
        client: httpx.AsyncClient
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://boundaries"
            ) as client,
        ):
            yield BoundaryResources(app, client, tmp_path)


@pytest.mark.parametrize("owner", ["requirement", "rule", "analysis"])
async def test_contradictory_inline_pin_is_retained_without_advancing_last_valid(
    resources: BoundaryResources, owner: str
) -> None:
    model: ArchitectureModel = pinned_boundary_model(WORKSPACE)
    original_raw: str = encode_model(model)
    first: httpx.Response = await resources.client.put(
        DRAFT_URL, json={"expected_version": 0, "model_json": original_raw}
    )
    assert first.status_code == 200, first.text
    original: DraftView = DraftView.model_validate_json(first.content)
    assert original.validation.valid
    contradictory: ArchitectureModel = changed_inline_pin(model, owner, "version_id")
    invalid_raw: str = encode_model(contradictory)
    saved: httpx.Response = await resources.client.put(
        DRAFT_URL, json={"expected_version": 1, "model_json": invalid_raw}
    )
    assert saved.status_code == 200, saved.text
    draft: DraftView = DraftView.model_validate_json(saved.content)
    assert not draft.validation.valid
    assert any(issue.code == "source_origin_mismatch" for issue in draft.validation.issues)
    assert draft.raw_json == invalid_raw
    assert draft.version == 2
    assert draft.last_valid_version == 1
    reopened: DraftView = DraftView.model_validate_json(
        (await resources.client.get(DRAFT_URL)).content
    )
    assert reopened.raw_json == invalid_raw
    last_valid: DraftView = DraftView.model_validate_json(
        (await resources.client.get(DRAFT_URL + "/last-valid")).content
    )
    assert last_valid.version == 1
    assert last_valid.raw_json == original_raw
    assert last_valid.canonical_json == original.canonical_json
    historical: DraftView = DraftView.model_validate_json(
        (await resources.client.get(DRAFT_URL + "/revisions/2")).content
    )
    assert historical.raw_json == invalid_raw
    assert not historical.validation.valid


async def test_readonly_task_creation_hides_foreign_and_unknown_projects(
    resources: BoundaryResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    container: AsyncContainer = resources.app.state.dishka_container
    sessions: async_sessionmaker[AsyncSession] = await container.get(
        async_sessionmaker[AsyncSession]
    )
    foreign_workspace: UUID = uuid4()
    foreign_project: UUID = uuid4()
    unknown_project: UUID = uuid4()
    session: AsyncSession
    async with sessions() as session, session.begin():
        session.add(WorkspaceRow(id=foreign_workspace, title="Foreign workspace"))
        await session.flush()
        session.add(WorkspaceRepositoryRow(workspace_id=foreign_workspace, repository_id=uuid4()))
        session.add(
            ProjectRow(id=foreign_project, workspace_id=foreign_workspace, title="Foreign project")
        )
    monkeypatch.setenv("SAA_LOCAL_ACTOR__CAN_WRITE", "false")
    reader_app: FastAPI = create_app()
    reader: httpx.AsyncClient
    async with (
        reader_app.router.lifespan_context(reader_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=reader_app), base_url="http://reader"
        ) as reader,
    ):
        foreign: httpx.Response = await reader.post(
            f"/api/projects/{foreign_project}/tasks",
            json={"title": "Hidden", "operation_id": str(uuid4())},
        )
        unknown: httpx.Response = await reader.post(
            f"/api/projects/{unknown_project}/tasks",
            json={"title": "Missing", "operation_id": str(uuid4())},
        )
        own: httpx.Response = await reader.post(
            f"/api/projects/{PROJECT}/tasks", json={"title": "Denied", "operation_id": str(uuid4())}
        )
    assert foreign.status_code == 404, foreign.text
    assert unknown.status_code == 404, unknown.text
    assert foreign.json() == unknown.json() == {"code": "not_found"}
    assert own.status_code == 403


async def uploaded_source_pin(
    resources: BoundaryResources,
) -> tuple[DocumentVersionView, SourcePin]:
    uploaded: httpx.Response = await resources.client.post(
        "/api/documents",
        params={"operation_id": str(uuid4()), "filename": "source.txt"},
        content=b"Original source.\nIndependent fragment.",
        headers={"content-type": "text/plain"},
    )
    assert uploaded.status_code == 201, uploaded.text
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    container: AsyncContainer = resources.app.state.dishka_container
    documents: DocumentService = await container.get(DocumentService)
    parsed: ParsedDocument = await documents.get_parsed_document(version.version_id)
    pin: SourcePin = SourcePin(
        id=evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            parsed.fragments[0].fragment_id,
            parsed.fragments[0].locator,
            "Original source.",
        ),
        document_id=version.file_id,
        version_id=version.version_id,
        sha256=version.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=parsed.parser_version,
        parse_digest=parse_digest(parsed),
        fragment_id=parsed.fragments[0].fragment_id,
        locator=parsed.fragments[0].locator,
        quote="Original source.",
    )
    return version, pin


async def test_source_pin_storage_outage_propagates_for_retryable_503(
    resources: BoundaryResources,
) -> None:
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await uploaded_source_pin(resources)
    container: AsyncContainer = resources.app.state.dishka_container
    verifier: SourcePinService = await container.get(SourcePinService)
    scope: RepositoryScope = RepositoryScope(WORKSPACE, uuid4())
    assert (await verifier.verify_source_pin(scope, pin)).verified
    stored_file: Path = resources.storage_root / version.storage_key
    original_bytes: bytes = await asyncio.to_thread(stored_file.read_bytes)
    await asyncio.to_thread(stored_file.unlink)
    await asyncio.to_thread(stored_file.mkdir)
    try:
        with pytest.raises(DocumentFailure) as caught:
            await verifier.verify_source_pin(scope, pin)
        assert caught.value.code == DocumentErrorCode.STORAGE_UNAVAILABLE
        assert resources.app.exception_handlers[DocumentFailure] is document_error
        response: JSONResponse = await document_error(Request({"type": "http"}), caught.value)
        assert response.status_code == 503
        assert response.body == b'{"code":"file_storage_unavailable"}'
    finally:
        await asyncio.to_thread(stored_file.rmdir)
        await asyncio.to_thread(stored_file.write_bytes, original_bytes)
    assert (await verifier.verify_source_pin(scope, pin)).verified
