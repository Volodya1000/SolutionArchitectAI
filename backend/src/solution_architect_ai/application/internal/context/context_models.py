from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final
from uuid import UUID

from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.documents import SourceLocator

SOURCE_UNIT_POLICY_VERSION: Final[str] = "source-units-1"


@dataclass(frozen=True)
class ContextPolicy:
    context_window: int
    output_limit: int
    service_tokens: int
    mode: StructuredMode = StructuredMode.JSON_TEXT
    correction_retries: int = 2

    def __post_init__(self) -> None:
        if (
            self.service_tokens < 0
            or self.correction_retries < 0
            or self.output_limit <= self.service_tokens
            or self.context_window <= self.output_limit + self.service_tokens
        ):
            raise ValueError("Invalid context policy: input and output budgets must be positive")


@dataclass(frozen=True)
class ContextFragment:
    file_id: UUID
    version_id: UUID
    sha256: str
    fragment_id: UUID
    locator: SourceLocator
    text: str
    offset: int
    total_length: int = 0
    table_header: str = ""


class SourceUnitKind(StrEnum):
    FRAGMENT = "fragment"
    LAYOUT_BLOCK = "layout_block"
    TABLE_ROW = "table_row"


@dataclass(frozen=True)
class SourceUnit:
    id: str
    kind: SourceUnitKind
    fragments: tuple[ContextFragment, ...]
    diagnostic: str | None = None
    oversized: bool = False


@dataclass(frozen=True)
class ContextSourceUnit:
    kind: SourceUnitKind
    fragment_ids: tuple[str, ...]
    complete: bool
    missing_fragments: int
    truncated_fragments: int
    partial_reason: str | None = None


@dataclass(frozen=True)
class SourceSelection:
    primary_fragment_ids: frozenset[str]
    context_fragment_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ContextPart:
    id: str
    fragments: tuple[ContextFragment, ...]
    messages: tuple[StructuredMessage, ...]
    token_estimate: int
    structural_fragment_ids: frozenset[str] = field(default_factory=frozenset)
    primary_fragment_ids: frozenset[str] | None = None
    source_units: tuple[ContextSourceUnit, ...] = ()

    def resolve_source_label(self, identifier: str) -> str:
        labels: dict[str, str] = {
            f"f{index}": str(fragment.fragment_id) for index, fragment in enumerate(self.fragments)
        }
        return labels.get(identifier, identifier)

    def owns_source(self, identifier: str) -> bool:
        return self.primary_fragment_ids is None or self.resolve_source_label(identifier) in (
            self.primary_fragment_ids
        )

    def is_context_only_source(self, identifier: str) -> bool:
        # Unknown labels remain visible as unverified candidates for human review.
        resolved: str = self.resolve_source_label(identifier)
        return not self.owns_source(identifier) and any(
            str(fragment.fragment_id) == resolved for fragment in self.fragments
        )


@dataclass(frozen=True)
class ExtractionWindow:
    fragments: tuple[ContextFragment, ...]
    primary_fragments: tuple[ContextFragment, ...]

    @property
    def primary_fragment_ids(self) -> frozenset[str]:
        return frozenset(str(item.fragment_id) for item in self.primary_fragments)


@dataclass(frozen=True)
class SourcePackingPlan:
    units: tuple[SourceUnit, ...]
    windows: tuple[ExtractionWindow, ...]
    selection: SourceSelection
    digest: str


@dataclass(frozen=True)
class ContextPack:
    digest: str
    parts: tuple[ContextPart, ...]
    total_fragments: int
    warnings: tuple[str, ...]
    source_units: tuple[SourceUnit, ...] = ()
    source_selection: SourceSelection | None = None
    source_unit_policy_version: str = SOURCE_UNIT_POLICY_VERSION
