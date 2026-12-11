from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.domain.documents import SourceLocator
from solution_architect_ai.domain.values import SourceRange


def _sha256(value: str) -> None:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise ValueError("Expected a SHA-256 hex digest")


@dataclass(frozen=True)
class DocumentVersionIdentity:
    document_id: UUID
    version_id: UUID
    sha256: str

    def __post_init__(self) -> None:
        _sha256(self.sha256)


@dataclass(frozen=True)
class ParseIdentity:
    parser_version: str
    digest: str

    def __post_init__(self) -> None:
        if not self.parser_version.strip():
            raise ValueError("Parser version is required")
        _sha256(self.digest)


@dataclass(frozen=True)
class CompleteEvidenceReference:
    document: DocumentVersionIdentity
    fragment_id: UUID
    locator: SourceLocator
    quote: str
    parse: ParseIdentity

    def __post_init__(self) -> None:
        SourceRange(self.locator.start, self.locator.end)
        if not self.quote.strip():
            raise ValueError("Complete evidence requires a nonblank quote")
