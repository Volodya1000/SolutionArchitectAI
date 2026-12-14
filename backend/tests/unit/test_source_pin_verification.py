from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
    evidence_matches,
    metadata_matches,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)


@pytest.fixture(name="source")
def source_fixture() -> tuple[SourcePin, DocumentVersionView, StoredParse]:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    fragment: DocumentFragment = DocumentFragment(UUID(int=3), "Sales must be retained.", locator)
    document: ParsedDocument = ParsedDocument(
        UUID(int=1),
        UUID(int=2),
        "a" * 64,
        "documents-v1",
        "Sales must be retained.\nOther evidence.",
        (fragment,),
    )
    version: DocumentVersionView = DocumentVersionView(
        file_id=document.file_id,
        version_id=document.version_id,
        task_id=UUID(int=4),
        sha256=document.sha256,
        mime_type="text/plain",
        size=38,
        original_name="sales.txt",
        uploaded_at=datetime(2026, 11, 29, tzinfo=UTC),
        storage_key="unused",
    )
    pin: SourcePin = SourcePin(
        evidence_identity(
            document.file_id,
            document.version_id,
            document.sha256,
            fragment.fragment_id,
            locator,
            fragment.text,
        ),
        document.file_id,
        document.version_id,
        document.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=document.parser_version,
        parse_digest="b" * 64,
        fragment_id=fragment.fragment_id,
        locator=locator,
        quote=fragment.text,
    )
    return pin, version, StoredParse(document=document, digest="b" * 64)


def test_exact_source_metadata_and_evidence_are_accepted(
    source: tuple[SourcePin, DocumentVersionView, StoredParse],
) -> None:
    pin: SourcePin
    version: DocumentVersionView
    saved: StoredParse
    pin, version, saved = source
    assert metadata_matches(pin, version)
    assert evidence_matches(pin, saved)


@pytest.mark.parametrize(
    "changed", ["document", "version", "hash", "size", "media", "name", "missing_size"]
)
def test_metadata_fields_are_checked_independently(
    source: tuple[SourcePin, DocumentVersionView, StoredParse], changed: str
) -> None:
    pin: SourcePin
    version: DocumentVersionView
    _saved: StoredParse
    pin, version, _saved = source
    substitutions: dict[str, SourcePin] = {
        "document": replace(pin, document_id=UUID(int=99)),
        "version": replace(pin, version_id=UUID(int=99)),
        "hash": replace(pin, sha256="f" * 64),
        "size": replace(pin, size_bytes=version.size + 1),
        "media": replace(pin, media_type="application/pdf"),
        "name": replace(pin, original_name="other.txt"),
        "missing_size": replace(pin, size_bytes=None),
    }
    assert not metadata_matches(substitutions[changed], version)


@pytest.mark.parametrize(
    "changed",
    [
        "parser",
        "digest",
        "missing_digest",
        "fragment",
        "quote",
        "empty_quote",
        "blank_quote",
        "missing_quote",
        "locator",
    ],
)
def test_evidence_fields_are_checked_without_earlier_identity_rejection(
    source: tuple[SourcePin, DocumentVersionView, StoredParse], changed: str
) -> None:
    pin: SourcePin
    _version: DocumentVersionView
    saved: StoredParse
    pin, _version, saved = source
    substitutions: dict[str, SourcePin] = {
        "parser": replace(pin, parser_version="unknown"),
        "digest": replace(pin, parse_digest="f" * 64),
        "missing_digest": replace(pin, parse_digest=None),
        "fragment": replace(pin, fragment_id=UUID(int=99)),
        "quote": replace(pin, quote="Other evidence."),
        "empty_quote": replace(pin, quote=""),
        "blank_quote": replace(pin, quote="   "),
        "missing_quote": replace(pin, quote=None),
        "locator": replace(pin, locator=SourceLocator(LocatorKind.LINES, 2, 2)),
    }
    assert not evidence_matches(substitutions[changed], saved)


@pytest.mark.parametrize(("start", "end"), [(0, 1), (2, 1), (1, 99)])
def test_agreeing_pin_and_saved_locator_cannot_bypass_range_validation(
    source: tuple[SourcePin, DocumentVersionView, StoredParse], start: int, end: int
) -> None:
    pin: SourcePin
    _version: DocumentVersionView
    saved: StoredParse
    pin, _version, saved = source
    forged: SourceLocator = SourceLocator(LocatorKind.LINES, start, end)
    fragment: DocumentFragment = replace(saved.document.fragments[0], locator=forged)
    document: ParsedDocument = replace(saved.document, fragments=(fragment,))
    assert not evidence_matches(
        replace(pin, locator=forged), StoredParse(document=document, digest=saved.digest)
    )


def test_unknown_saved_parser_cannot_be_approved_by_matching_pin(
    source: tuple[SourcePin, DocumentVersionView, StoredParse],
) -> None:
    pin: SourcePin
    _version: DocumentVersionView
    saved: StoredParse
    pin, _version, saved = source
    document: ParsedDocument = replace(saved.document, parser_version="documents-v99")
    assert not evidence_matches(
        replace(pin, parser_version="documents-v99"),
        StoredParse(document=document, digest=saved.digest),
    )


@pytest.mark.anyio
@pytest.mark.parametrize("corrupt", [None, "metadata", "identity", "evidence"])
async def test_bulk_pinned_reads_verify_each_claim_and_parse_each_version_once(
    source: tuple[SourcePin, DocumentVersionView, StoredParse],
    corrupt: str | None,
) -> None:
    pin: SourcePin
    version: DocumentVersionView
    saved: StoredParse
    pin, version, saved = source
    quote: str = "Sales"
    if corrupt == "evidence":
        quote = "Unrelated text"
    second: SourcePin = replace(
        pin,
        id=evidence_identity(
            pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, quote
        ),
        quote=quote,
    )
    if corrupt == "metadata":
        second = replace(second, size_bytes=999)
    if corrupt == "identity":
        second = replace(second, id=UUID(int=999))
    documents: Mock = Mock(spec=DocumentService)
    documents.get_version_in_workspace.return_value = version
    documents.get_parse_in_workspace.return_value = saved
    service: SourcePinService = SourcePinService(documents)
    scope: RepositoryScope = RepositoryScope(UUID(int=5), UUID(int=6))

    if corrupt is None:
        assert await service.read_pinned_parses(scope, (pin, second)) == (saved,)
    else:
        with pytest.raises(ArchitectureFailure) as failure:
            await service.read_pinned_parses(scope, (pin, second))
        assert failure.value.code == "source_pin_unverifiable"
    documents.get_version_in_workspace.assert_awaited_once_with(pin.version_id, scope.workspace_id)
    documents.get_parse_in_workspace.assert_awaited_once_with(pin.version_id, scope.workspace_id)


@pytest.mark.anyio
async def test_pinned_export_rejects_another_tasks_document_before_reading_its_text(
    source: tuple[SourcePin, DocumentVersionView, StoredParse],
) -> None:
    documents: Mock = Mock(spec=DocumentService)
    documents.get_version_in_workspace.return_value = source[1]
    scope: RepositoryScope = RepositoryScope(UUID(int=5), UUID(int=6))
    with pytest.raises(Missing):
        await SourcePinService(documents).read_pinned_parses(
            scope, (source[0],), task_id=UUID(int=7)
        )
    documents.get_parse_in_workspace.assert_not_awaited()
