from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Final
from unittest.mock import create_autospec
from uuid import UUID

import pytest
from pypdf import PdfWriter

from solution_architect_ai.application.errors.document_errors import (
    DocumentErrorCode,
    DocumentFailure,
)
from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
    evidence_matches,
)
from solution_architect_ai.application.internal.context.context_identity import (
    ContextRendering,
    context_digest,
)
from solution_architect_ai.application.internal.context.context_models import ContextPolicy
from solution_architect_ai.application.internal.documents.document_identity import (
    PARSED_DOCUMENT,
    parse_digest,
)
from solution_architect_ai.application.internal.prompts.revisions import extraction_revision
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.outbound.document_models import StagedFile
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.document_protocols import DocumentStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import (
    DOCX_PARSER_VERSION,
    DocumentFragment,
    ParsedDocument,
)
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.infrastructure.parsers.document_validator import DOCX_MIME
from solution_architect_ai.infrastructure.storage.local_files_storage import LocalFileStorage

FIXTURES: Final[Path] = Path(__file__).parents[1] / "fixtures/docx-headings"


@dataclass(frozen=True)
class DocxCase:
    saved: StoredParse
    version: DocumentVersionView
    storage: LocalFileStorage
    service: DocumentService
    scope: RepositoryScope


def historical_document() -> ParsedDocument:
    return PARSED_DOCUMENT.validate_json((FIXTURES / "legacy-localized.parse.json").read_bytes())


def parsed_docx(parser_version: str | None = None) -> ParsedDocument:
    old: ParsedDocument = historical_document()
    return DocumentParser().parse(
        old.file_id,
        old.version_id,
        (FIXTURES / "legacy-localized.docx").read_bytes(),
        "localized.docx",
        DOCX_MIME,
        parser_version=parser_version,
    )


def source_pin(saved: StoredParse, version: DocumentVersionView) -> SourcePin:
    document: ParsedDocument = saved.document
    item: DocumentFragment = document.fragments[1]
    return SourcePin(
        evidence_identity(
            document.file_id,
            document.version_id,
            document.sha256,
            item.fragment_id,
            item.locator,
            item.text,
        ),
        document.file_id,
        document.version_id,
        document.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=document.parser_version,
        parse_digest=saved.digest,
        fragment_id=item.fragment_id,
        locator=item.locator,
        quote=item.text,
    )


async def chunks(content: bytes) -> AsyncGenerator[bytes]:
    yield content


def make_service(
    version: DocumentVersionView,
    storage: LocalFileStorage,
    saved: StoredParse,
    monkeypatch: pytest.MonkeyPatch,
) -> DocumentService:
    store: DocumentStore = create_autospec(DocumentStore, instance=True)

    async def get_version(_version_id: UUID) -> DocumentVersionView:
        return version

    async def scoped_version(_version_id: UUID, _workspace_id: UUID) -> DocumentVersionView:
        return version

    async def get_parse(_version_id: UUID) -> StoredParse:
        return saved

    async def scoped_parse(_version_id: UUID, _workspace_id: UUID) -> StoredParse:
        return saved

    async def save_parse(_parsed: StoredParse) -> StoredParse:
        raise AssertionError("Immutable historical parses must not be rewritten")

    @asynccontextmanager
    async def open_store() -> AsyncGenerator[DocumentStore]:
        yield store

    context: StoreContext[DocumentStore] = create_autospec(StoreContext, instance=True)
    monkeypatch.setattr(context, "open", open_store)
    monkeypatch.setattr(store, "get_version", get_version)
    monkeypatch.setattr(store, "get_version_in_workspace", scoped_version)
    monkeypatch.setattr(store, "get_parse", get_parse)
    monkeypatch.setattr(store, "get_parse_in_workspace", scoped_parse)
    monkeypatch.setattr(store, "save_parse", save_parse)
    return DocumentService(context, storage, DocumentParser())


async def docx_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    parser_version: str,
) -> DocxCase:
    document: ParsedDocument = (
        historical_document() if parser_version == "documents-v1" else parsed_docx()
    )
    saved: StoredParse = StoredParse(document=document, digest=parse_digest(document))
    content: bytes = (FIXTURES / "legacy-localized.docx").read_bytes()
    version: DocumentVersionView = DocumentVersionView(
        file_id=document.file_id,
        version_id=document.version_id,
        task_id=UUID(int=103),
        sha256=document.sha256,
        mime_type=DOCX_MIME,
        size=len(content),
        original_name="localized.docx",
        uploaded_at=datetime(2026, 12, 11, tzinfo=UTC),
        storage_key=f"{UUID(int=103)}/{document.version_id}",
    )
    storage: LocalFileStorage = LocalFileStorage(tmp_path)
    staged: StagedFile = await storage.stage(chunks(content))
    await storage.publish(staged, version.storage_key)
    await storage.discard(staged)
    return DocxCase(
        saved,
        version,
        storage,
        make_service(version, storage, saved, monkeypatch),
        RepositoryScope(UUID(int=104), UUID(int=105)),
    )


def test_historical_parser_reproduces_actual_prechange_fixture_exactly() -> None:
    old: ParsedDocument = historical_document()
    assert parsed_docx("documents-v1") == old
    assert parse_digest(old) == "877247b77009bfd4c4c13dfc44f715237b00eeeb7d4db9f14574f02b32ec5b12"
    assert [item.locator.section for item in old.fragments] == ["", ""]


def test_new_docx_identity_enriches_sections_without_changing_text_or_positions() -> None:
    old: ParsedDocument = historical_document()
    new: ParsedDocument = parsed_docx()
    assert new.parser_version == DOCX_PARSER_VERSION
    assert new.text == old.text
    assert [item.text for item in new.fragments] == [item.text for item in old.fragments]
    assert [replace(item.locator, section="") for item in new.fragments] == [
        item.locator for item in old.fragments
    ]
    assert [item.locator.section for item in new.fragments] == [
        "Раздел проверки доступа",
        "Раздел проверки доступа",
    ]
    assert not (
        {item.fragment_id for item in new.fragments} & {item.fragment_id for item in old.fragments}
    )
    assert parse_digest(new) != parse_digest(old)
    policy: ContextPolicy = ContextPolicy(12288, 6912, 256)
    rendering: ContextRendering = ContextRendering(extraction_revision(), ())
    assert context_digest((new,), (), "task", "schema", policy, rendering) != context_digest(
        (old,), (), "task", "schema", policy, rendering
    )


@pytest.mark.anyio
@pytest.mark.parametrize("parser_version", ["documents-v1", DOCX_PARSER_VERSION])
async def test_immutable_docx_cache_reproduction_and_public_pin_chain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    parser_version: str,
) -> None:
    case: DocxCase = await docx_case(tmp_path, monkeypatch, parser_version)
    assert await case.service.get_parsed_document(case.version.version_id) == case.saved.document
    assert (
        await case.service.get_parse_in_workspace(case.version.version_id, case.scope.workspace_id)
        == case.saved
    )
    pin: SourcePin = source_pin(case.saved, case.version)
    service: SourcePinService = SourcePinService(case.service)
    assert (await service.verify_source_pin(case.scope, pin)).verified
    assert await service.read_pinned_parses(case.scope, (pin,)) == (case.saved,)


@pytest.mark.anyio
async def test_workspace_reproduction_rejects_unknown_saved_parser_even_with_matching_digest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case: DocxCase = await docx_case(tmp_path, monkeypatch, "documents-v1")
    forged: ParsedDocument = replace(case.saved.document, parser_version="documents-v99")
    saved: StoredParse = StoredParse(document=forged, digest=parse_digest(forged))
    service: DocumentService = make_service(case.version, case.storage, saved, monkeypatch)
    with pytest.raises(DocumentFailure) as failure:
        await service.get_parse_in_workspace(case.version.version_id, case.scope.workspace_id)
    assert failure.value.code == DocumentErrorCode.CORRUPT_PARSE
    assert not (
        await SourcePinService(service).verify_source_pin(
            case.scope, source_pin(saved, case.version)
        )
    ).verified


@pytest.mark.anyio
async def test_original_bytes_are_verified_even_when_cached_parse_is_valid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case: DocxCase = await docx_case(tmp_path, monkeypatch, "documents-v1")
    case.storage.path(case.version.storage_key).write_bytes(b"changed original bytes")
    with pytest.raises(DocumentFailure) as failure:
        await case.service.get_parse_in_workspace(case.version.version_id, case.scope.workspace_id)
    assert failure.value.code == DocumentErrorCode.CORRUPT_FILE


@pytest.mark.parametrize("server_mime", [None, "application/pdf", "text/plain"])
def test_docx_v2_pin_claim_cannot_substitute_for_server_owned_document_type(
    server_mime: str | None,
) -> None:
    document: ParsedDocument = parsed_docx()
    saved: StoredParse = StoredParse(document=document, digest=parse_digest(document))
    version: DocumentVersionView = DocumentVersionView(
        file_id=document.file_id,
        version_id=document.version_id,
        task_id=UUID(int=103),
        sha256=document.sha256,
        mime_type=DOCX_MIME,
        size=1,
        original_name="localized.docx",
        uploaded_at=datetime(2026, 12, 11, tzinfo=UTC),
        storage_key="unused",
    )
    pin: SourcePin = source_pin(saved, version)
    assert evidence_matches(pin, saved, version)
    assert not evidence_matches(
        pin,
        saved,
        None if server_mime is None else version.model_copy(update={"mime_type": server_mime}),
    )


@pytest.mark.parametrize("parser_version", ["documents-v99", ""])
def test_unknown_requested_parser_is_not_silently_replaced_by_default(parser_version: str) -> None:
    with pytest.raises(DocumentFailure) as failure:
        parsed_docx(parser_version)
    assert failure.value.code == DocumentErrorCode.CORRUPT_PARSE


@pytest.mark.parametrize("kind", ["pdf", "markdown"])
def test_docx_parser_version_is_rejected_for_other_authoritative_formats(kind: str) -> None:
    output: BytesIO = BytesIO()
    writer: PdfWriter = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(output)
    content: bytes = output.getvalue() if kind == "pdf" else b"# Source\nA rule."
    mime: str = "application/pdf" if kind == "pdf" else "text/markdown"
    with pytest.raises(DocumentFailure) as failure:
        DocumentParser().parse(
            UUID(int=101),
            UUID(int=102),
            content,
            f"source.{kind}",
            mime,
            parser_version=DOCX_PARSER_VERSION,
        )
    assert failure.value.code == DocumentErrorCode.CORRUPT_PARSE


@pytest.mark.anyio
async def test_batch_reproduces_version_once_but_verifies_each_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: DocxCase = await docx_case(tmp_path, monkeypatch, DOCX_PARSER_VERSION)
    pin: SourcePin = source_pin(case.saved, case.version)
    reads: list[UUID] = []
    original: Callable[[UUID, UUID], Awaitable[StoredParse]] = case.service.get_parse_in_workspace

    async def counted(version_id: UUID, workspace_id: UUID) -> StoredParse:
        reads.append(version_id)
        return await original(version_id, workspace_id)

    monkeypatch.setattr(case.service, "get_parse_in_workspace", counted)
    verifier: SourcePinService = SourcePinService(case.service)
    results: tuple[SourceVerification, ...] = await verifier.verify_source_pins(
        case.scope, (pin, replace(pin, parse_digest="0" * 64), replace(pin, quote="wrong"), pin)
    )
    assert [result.verified for result in results] == [True, False, False, True]
    assert reads == [pin.version_id]
    assert (await verifier.verify_source_pin(case.scope, pin)).verified
    assert reads == [pin.version_id, pin.version_id]
