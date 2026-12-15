from dataclasses import dataclass, field
from math import isfinite
from uuid import UUID

from solution_architect_ai.application.internal.context.source_ranges import (
    source_range_alias,
    source_range_bounds,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
    input_token_budget,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    Renderer,
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.documents import SourceLocator
from solution_architect_ai.token_budget import TokenBudget


@dataclass(frozen=True)
class ContextPolicy:
    context_window: int
    output_limit: int
    service_tokens: int
    mode: StructuredMode = StructuredMode.JSON_TEXT
    correction_retries: int = 2
    input_limit: int | None = None
    shared_context: bool = True
    response_expansion: float = 2.0

    def __post_init__(self) -> None:
        try:
            TokenBudget(
                self.context_window,
                self.output_limit,
                self.service_tokens,
                self.input_limit,
                self.shared_context,
            )
        except ValueError as error:
            raise ValueError(f"Invalid context policy: {error}") from error
        invalid_reserves: bool = self.correction_retries < 0
        invalid_estimate: bool = self.response_expansion <= 0 or not isfinite(
            self.response_expansion
        )
        invalid_input: bool = self.input_limit is not None and self.input_limit <= 0
        if invalid_reserves or invalid_estimate or invalid_input or self.input_budget <= 0:
            raise ValueError("Invalid context policy: input and output budgets must be positive")

    @property
    def input_budget(self) -> int:
        return input_token_budget(
            self.context_window,
            self.output_limit,
            self.service_tokens,
            self.input_limit,
            shared_context=self.shared_context,
        )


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


@dataclass(frozen=True)
class ContextPart:
    id: str
    fragments: tuple[ContextFragment, ...]
    messages: tuple[StructuredMessage, ...]
    token_estimate: int
    structural_fragment_ids: frozenset[str] = field(default_factory=frozenset)
    primary_fragment_ids: frozenset[str] | None = None
    extraction_contract_version: str = "requirements-1"

    renderer: Renderer = Renderer.CURRENT

    def request(self, profile: ModelProfile) -> StructuredRequest:
        return StructuredRequest(self.messages, profile, renderer=self.renderer)

    def resolve_source_label(self, identifier: str) -> str:
        if not identifier.startswith("f") or "-" in identifier:
            return identifier
        labels: dict[str, str] = {
            f"f{index}": str(fragment.fragment_id) for index, fragment in enumerate(self.fragments)
        }
        if self.extraction_contract_version in {
            "requirements-5",
            "requirements-6",
            "requirements-7",
            "requirements-8",
        }:
            labels = {
                source_range_alias(index, start, end, len(fragment.text)): str(fragment.fragment_id)
                for index, fragment in enumerate(self.fragments)
                for start, end in source_range_bounds(fragment.text)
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
class ContextPack:
    digest: str
    parts: tuple[ContextPart, ...]
    total_fragments: int
    warnings: tuple[str, ...]
