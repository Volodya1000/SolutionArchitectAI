from dataclasses import dataclass, field
from uuid import UUID

from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.evidence import (
    CompleteEvidenceReference,
    DocumentVersionIdentity,
    ParseIdentity,
)
from solution_architect_ai.domain.documents import SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


@dataclass(frozen=True)
# Frozen domain/wire record preserves the approved flat contract.
class SourcePin:  # pylint: disable=too-many-instance-attributes
    """Complete evidence IDs bind document/version/SHA, fragment, locator and quote."""

    id: UUID
    document_id: UUID
    version_id: UUID
    sha256: str
    path: str = ""
    section: str = ""
    alias: str | None = None
    media_type: str | None = None
    original_name: str | None = None
    size_bytes: int | None = None
    fragment_id: UUID | None = None
    locator: SourceLocator | None = None
    quote: str | None = None
    parser_version: str | None = None
    parse_digest: str | None = None
    external_document_id: str | None = None
    external_version_id: str | None = None
    evidence_status: EvidenceStatus = EvidenceStatus.UNVERIFIED
    evidence_reason: str | None = None

    def complete_evidence(self) -> CompleteEvidenceReference:
        if (
            self.fragment_id is None
            or self.locator is None
            or self.quote is None
            or self.parser_version is None
            or self.parse_digest is None
        ):
            raise ValueError(
                "Complete evidence requires a fragment, locator, quote and parse identity"
            )
        return CompleteEvidenceReference(
            DocumentVersionIdentity(self.document_id, self.version_id, self.sha256),
            self.fragment_id,
            self.locator,
            self.quote,
            ParseIdentity(self.parser_version, self.parse_digest),
        )


@dataclass(frozen=True)
class RequirementCoverage:
    complete: bool = False
    total_fragments: int = 0
    processed_fragments: int = 0
    warnings: tuple[str, ...] = ()
    subject_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class Requirement:
    id: UUID
    revision: int
    code: str | None
    category: RequirementCategory
    original_text: str
    normalized_text: str
    status: str
    evidence: tuple[SourcePin, ...] = ()
    coverage: RequirementCoverage = field(default_factory=RequirementCoverage)


@dataclass(frozen=True)
class RuleException:
    id: UUID
    scope_ids: tuple[UUID, ...]
    basis: str
    text: str


@dataclass(frozen=True)
class RuleFormalization:
    status: str = "not_run"
    language: str | None = None
    expression: str | None = None
    validator_id: str | None = None
    validator_version: str | None = None


@dataclass(frozen=True)
class ArchitectureRule:
    id: UUID
    revision: int
    code: str | None
    text: str
    summary: str
    mandatory: bool
    exceptions: tuple[RuleException, ...] = ()
    evidence: tuple[SourcePin, ...] = ()
    formalization: RuleFormalization = field(default_factory=RuleFormalization)


__all__ = (
    "ArchitectureRule",
    "EntityRevision",
    "Requirement",
    "RequirementCoverage",
    "RuleException",
    "RuleFormalization",
    "SourcePin",
)
