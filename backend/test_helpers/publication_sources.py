from collections.abc import AsyncGenerator
from uuid import uuid4

from backend.test_helpers.architecture_resources import PublicationResources
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument


async def source_bytes() -> AsyncGenerator[bytes]:
    yield b"Source evidence retained across publication and restart.\n"


async def upload_publication_pin(resources: PublicationResources) -> SourcePin:
    documents: DocumentService = await resources.app.state.dishka_container.get(DocumentService)
    version: DocumentVersionView = await documents.upload(
        UploadDocument(
            operation_id=uuid4(), filename="publication-source.txt", mime_type="text/plain"
        ),
        source_bytes(),
    )
    parsed: ParsedDocument = await documents.get_parsed_document(version.version_id)
    fragment: DocumentFragment = parsed.fragments[0]
    quote: str = "Source evidence retained across publication and restart."
    return SourcePin(
        evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            fragment.fragment_id,
            fragment.locator,
            quote,
        ),
        version.file_id,
        version.version_id,
        version.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=parsed.parser_version,
        parse_digest=parse_digest(parsed),
        fragment_id=fragment.fragment_id,
        locator=fragment.locator,
        quote=quote,
    )
