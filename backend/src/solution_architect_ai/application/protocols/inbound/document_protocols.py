"""Document read capabilities shared by application consumers."""

from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.domain.documents import ParsedDocument


class ParsedDocumentReader(Protocol):
    async def get_parsed_document(self, version_id: UUID) -> ParsedDocument: ...


class DocumentVersionReader(Protocol):
    async def get_version(self, version_id: UUID) -> DocumentVersionView: ...


class DocumentContentReader(DocumentVersionReader, Protocol):
    async def read(self, version_id: UUID) -> bytes: ...


class DocumentReader(ParsedDocumentReader, DocumentContentReader, Protocol):
    """Extraction needs metadata, parsing and byte verification."""


class WorkspaceDocumentReader(Protocol):
    async def get_version_in_workspace(
        self, version_id: UUID, workspace_id: UUID
    ) -> DocumentVersionView: ...
    async def get_parse_in_workspace(self, version_id: UUID, workspace_id: UUID) -> StoredParse: ...
    async def read_in_workspace(self, version_id: UUID, workspace_id: UUID) -> bytes: ...
