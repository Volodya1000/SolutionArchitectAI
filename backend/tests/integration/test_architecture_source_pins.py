from collections.abc import AsyncGenerator
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter
from sqlalchemy import URL, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.test_helpers.postgres_isolation import isolated_test_database
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.models.source_models import SourceVerification
from solution_architect_ai.application.models.task_models import RepositoryScope
from solution_architect_ai.application.services.document_identity import (
    PARSED_DOCUMENT,
    parse_digest,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.source_pin_service import SourcePinService
from solution_architect_ai.config.settings import Settings, load_settings
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument, SourceLocator
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.infrastructure.storage.local_files_storage import LocalFileStorage
from solution_architect_ai.persistence.architecture.models import (
    SourcePublicationPinRow,
    SourceReservationRow,
)
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.documents.document_models import (
    DocumentFragmentRow,
    ParsedDocumentRow,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
TASK: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")


async def upload_pin(service: DocumentService) -> tuple[DocumentVersionView, SourcePin]:
    version: DocumentVersionView = await service.upload(
        UploadDocument(operation_id=uuid4(), filename="source.txt", mime_type="text/plain"),
        content_chunks(b"Original source.\nIndependent fragment."),
    )
    parsed: ParsedDocument = await service.get_parsed_document(version.version_id)
    return version, SourcePin(
        evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            parsed.fragments[0].fragment_id,
            parsed.fragments[0].locator,
            "Original source.",
        ),
        version.file_id,
        version.version_id,
        version.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=parsed.parser_version,
        parse_digest=parse_digest(parsed),
        fragment_id=parsed.fragments[0].fragment_id,
        locator=parsed.fragments[0].locator,
        quote="Original source.",
    )


async def content_chunks(content: bytes) -> AsyncGenerator[bytes]:
    yield content


@pytest.fixture(name="documents")
async def document_resources(
    tmp_path: Path,
) -> AsyncGenerator[tuple[DocumentService, Path, async_sessionmaker[AsyncSession]]]:
    settings: Settings = load_settings(Path.cwd(), "test")
    database: str
    async with isolated_test_database(settings.database) as database:
        url: URL = URL.create(
            "postgresql+psycopg",
            username=settings.database.user,
            password=settings.database.credentials.password.get_secret_value(),
            host=settings.database.host,
            port=settings.database.port,
            database=database,
        )
        engine: AsyncEngine = create_async_engine(url)
        sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine, expire_on_commit=False
        )
        service: DocumentService = DocumentService(
            SqlAlchemyStoreContext(
                sessions,
                partial(
                    SqlAlchemyDocumentStore, task_id=UUID("10000000-0000-4000-8000-000000000002")
                ),
            ),
            LocalFileStorage(tmp_path),
            DocumentParser(),
        )
        try:
            yield service, tmp_path, sessions
        finally:
            await engine.dispose()


async def test_workspace_pin_reads_allow_neighbor_task_and_hide_another_workspace(
    documents: tuple[DocumentService, Path, async_sessionmaker[AsyncSession]],
) -> None:
    service: DocumentService = documents[0]
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await upload_pin(service)
    neighbor_id: UUID = uuid4()
    session: AsyncSession
    async with documents[2]() as session, session.begin():
        owner: TaskRow | None = await session.get(TaskRow, TASK)
        assert owner is not None
        session.add(
            TaskRow(
                id=neighbor_id,
                project_id=owner.project_id,
                repository_id=owner.repository_id,
                title="Neighbor",
            )
        )
    neighbor: DocumentService = DocumentService(
        SqlAlchemyStoreContext(documents[2], partial(SqlAlchemyDocumentStore, task_id=neighbor_id)),
        LocalFileStorage(documents[1]),
        DocumentParser(),
    )
    verifier: SourcePinService = SourcePinService(neighbor)
    assert (await verifier.verify_source_pins(RepositoryScope(WORKSPACE, uuid4()), (pin,)))[
        0
    ].verified
    assert (
        await neighbor.read_in_workspace(version.version_id, WORKSPACE)
        == b"Original source.\nIndependent fragment."
    )
    with pytest.raises(Missing, match="document_version"):
        await verifier.verify_source_pins(RepositoryScope(uuid4(), uuid4()), (pin,))
    with pytest.raises(Missing, match="document_version"):
        await neighbor.get_version(version.version_id)


async def test_repeated_publication_check_rejects_even_valid_quote_substitution_with_same_id(
    documents: tuple[DocumentService, Path, async_sessionmaker[AsyncSession]],
) -> None:
    _version: DocumentVersionView
    pin: SourcePin
    _version, pin = await upload_pin(documents[0])
    verifier: SourcePinService = SourcePinService(documents[0])
    scope: RepositoryScope = RepositoryScope(WORKSPACE, uuid4())
    first: SourceVerification = await verifier.verify_source_pin(scope, pin)
    assert first.verified
    assert await verifier.verify_source_pin(scope, pin) == first
    replaced: SourceVerification = await verifier.verify_source_pin(
        scope, replace(pin, quote="Original")
    )
    assert not replaced.verified
    assert replaced.reason == "source_identity_mismatch"


async def test_pin_verifier_checks_all_evidence_fields(
    documents: tuple[DocumentService, Path, async_sessionmaker[AsyncSession]],
) -> None:

    service: DocumentService = documents[0]
    version: DocumentVersionView = await service.upload(
        UploadDocument(operation_id=uuid4(), filename="requirements.txt", mime_type="text/plain"),
        content_chunks(b"Sales data must be retained.\nReports must show totals."),
    )
    parsed: ParsedDocument = await service.get_parsed_document(version.version_id)

    pin: SourcePin = SourcePin(
        id=evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            parsed.fragments[0].fragment_id,
            parsed.fragments[0].locator,
            "Sales data must be retained.",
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
        quote="Sales data must be retained.",
    )
    scope: RepositoryScope = RepositoryScope(UUID("10000000-0000-4000-8000-000000000004"), uuid4())
    verifier: SourcePinService = SourcePinService(service)
    verified: tuple[SourceVerification, ...] = await verifier.verify_source_pins(scope, (pin,))
    assert len(verified) == 1
    assert verified[0].verified
    assert verified[0].source_id == pin.id
    assert verified[0].version_id == version.version_id
    bad_pins: tuple[SourcePin, ...] = (
        replace(pin, sha256="f" * 64),
        replace(pin, document_id=uuid4()),
        replace(pin, size_bytes=version.size + 1),
        replace(pin, media_type="application/pdf"),
        replace(pin, original_name="other.txt"),
        replace(pin, parser_version="unknown"),
        replace(pin, parse_digest="0" * 64),
        replace(pin, fragment_id=uuid4()),
        replace(pin, quote=parsed.fragments[1].text),
        replace(pin, locator=replace(parsed.fragments[0].locator, start=2, end=2)),
        replace(pin, size_bytes=None),
        replace(pin, parse_digest=None),
    )
    bad: SourcePin
    for bad in bad_pins:
        result: tuple[SourceVerification, ...] = await verifier.verify_source_pins(scope, (bad,))
        assert len(result) == 1
        assert not result[0].verified, bad
        assert result[0].reason


async def test_pin_verifier_detects_original_byte_corruption(
    documents: tuple[DocumentService, Path, async_sessionmaker[AsyncSession]],
) -> None:
    service: DocumentService = documents[0]
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await upload_pin(service)
    verifier: SourcePinService = SourcePinService(service)
    assert (await verifier.verify_source_pins(RepositoryScope(WORKSPACE, uuid4()), (pin,)))[
        0
    ].verified
    (documents[1] / version.storage_key).write_bytes(b"Corrupted source")
    result: tuple[SourceVerification, ...] = await verifier.verify_source_pins(
        RepositoryScope(UUID("10000000-0000-4000-8000-000000000004"), uuid4()), (pin,)
    )
    assert len(result) == 1
    assert not result[0].verified
    assert result[0].reason == "document_file_corrupt"


@pytest.mark.parametrize("corruption", ["digest", "fragment", "forged_range"])
async def test_pin_verifier_rejects_corrupted_saved_parse(
    documents: tuple[DocumentService, Path, async_sessionmaker[AsyncSession]], corruption: str
) -> None:
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await upload_pin(documents[0])
    session: AsyncSession
    async with documents[2]() as session, session.begin():
        if corruption == "digest":
            await session.execute(
                update(ParsedDocumentRow)
                .where(ParsedDocumentRow.version_id == version.version_id)
                .values(digest="f" * 64)
            )
        elif corruption == "fragment":
            await session.execute(
                update(DocumentFragmentRow)
                .where(DocumentFragmentRow.fragment_id == pin.fragment_id)
                .values(text="Substituted fragment")
            )
        else:
            parsed: ParsedDocument = await documents[0].get_parsed_document(version.version_id)
            bad_fragment: DocumentFragment = replace(
                parsed.fragments[0], locator=replace(parsed.fragments[0].locator, start=99, end=99)
            )
            forged: ParsedDocument = replace(
                parsed, fragments=(bad_fragment, *parsed.fragments[1:])
            )
            await session.execute(
                update(ParsedDocumentRow)
                .where(ParsedDocumentRow.version_id == version.version_id)
                .values(
                    body=PARSED_DOCUMENT.dump_json(forged, exclude={"structure"}).decode(),
                    digest=parse_digest(forged),
                )
            )
            await session.execute(
                update(DocumentFragmentRow)
                .where(DocumentFragmentRow.fragment_id == pin.fragment_id)
                .values(
                    locator_json=TypeAdapter(SourceLocator).dump_json(bad_fragment.locator).decode()
                )
            )
            pin = replace(
                pin,
                locator=bad_fragment.locator,
                parse_digest=parse_digest(forged),
                id=evidence_identity(
                    pin.document_id,
                    pin.version_id,
                    pin.sha256,
                    pin.fragment_id,
                    bad_fragment.locator,
                    pin.quote,
                ),
            )
    results: tuple[SourceVerification, ...] = await SourcePinService(
        documents[0]
    ).verify_source_pins(RepositoryScope(WORKSPACE, uuid4()), (pin,))
    assert len(results) == 1
    assert not results[0].verified
    assert results[0].reason == "parsed_document_corrupt"


async def test_reservation_and_publication_pin_protect_original_parse_and_fragments(
    documents: tuple[DocumentService, Path, async_sessionmaker[AsyncSession]],
) -> None:
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await upload_pin(documents[0])
    operation_id: UUID = uuid4()
    session: AsyncSession
    async with documents[2]() as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=ActorContext.local(TASK)
        )
        await store.reserve_sources(operation_id, (version.version_id, version.version_id))
    async with documents[2]() as session:
        assert list(await session.scalars(select(SourceReservationRow.version_id))) == [
            version.version_id
        ]
    with pytest.raises(IntegrityError, match="Architecture source is retained"):
        async with documents[2]() as session, session.begin():
            await session.execute(
                delete(DocumentFragmentRow).where(
                    DocumentFragmentRow.fragment_id == pin.fragment_id
                )
            )
    async with documents[2]() as session, session.begin():
        store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(TASK))
        await store.finalize_source_pins(operation_id, "a" * 40)
    async with documents[2]() as session:
        assert not list(await session.scalars(select(SourceReservationRow.version_id)))
        assert list(await session.scalars(select(SourcePublicationPinRow.commit_sha))) == ["a" * 40]
    with pytest.raises(IntegrityError, match="Architecture source is retained"):
        async with documents[2]() as session, session.begin():
            await session.execute(
                update(ParsedDocumentRow)
                .where(ParsedDocumentRow.version_id == version.version_id)
                .values(digest="0" * 64)
            )
    assert (
        await SourcePinService(documents[0]).verify_source_pins(
            RepositoryScope(WORKSPACE, uuid4()), (pin,)
        )
    )[0].verified
