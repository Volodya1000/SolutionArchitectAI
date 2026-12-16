import json
from collections.abc import Iterator
from dataclasses import asdict
from itertools import groupby
from typing import Literal
from uuid import UUID

from solution_architect_ai.application.internal.context.context_errors import ContextTooLarge
from solution_architect_ai.application.internal.context.context_identity import (
    ContextRendering,
    context_digest,
    part_digest,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPack,
    ContextPart,
    ContextPolicy,
    ExtractionWindow,
)
from solution_architect_ai.application.internal.context.context_payload import (
    ContextPayload,
    InventoryContextPayload,
    InventoryPromptFragment,
    PromptFragment,
)
from solution_architect_ai.application.internal.context.extraction.response_estimator import (
    estimate_inventory_tokens,
    estimate_response_tokens,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
    RequirementsInventory,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ClassifiedInventory,
    ExtractiveInventory,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    extraction_renderer,
)
from solution_architect_ai.application.internal.prompts.revisions import (
    ExtractionRevision,
    FragmentFormat,
    extraction_revision,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    render_messages,
    token_messages,
)
from solution_architect_ai.application.internal.validation.extraction_inventory import (
    contradicts_parser_heading,
)
from solution_architect_ai.application.internal.validation.extractive_inventory import wraps_line
from solution_architect_ai.application.internal.validation.markdown_structure import (
    separator_fragment_ids,
    structural_fragment_ids,
    table_header,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import (
    Renderer,
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import TokenCounter
from solution_architect_ai.domain.documents import DocumentFragment, LocatorKind, ParsedDocument
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import CoverageWarning


def line_groups(bindings: dict[str, ContextFragment]) -> list[list[str]]:
    """Keep a Markdown line and its soft wraps visible without losing selectable subranges."""
    groups: list[list[str]] = []
    previous: ContextFragment | None = None
    for alias, current in bindings.items():
        if current.locator.kind != LocatorKind.LINES:
            previous = None
            continue
        if previous is None or (
            previous.fragment_id != current.fragment_id and not wraps_line(previous, current)
        ):
            groups.append([])
        groups[-1].append(alias)
        previous = current
    return [group for group in groups if len(group) > 1]


class ExtractionContextBuilder:
    def __init__(
        self,
        token_counter: TokenCounter,
        context_policy: ContextPolicy,
        *,
        prompt: ExtractionRevision | None = None,
        renderer: Renderer | None = None,
    ) -> None:
        self.token_counter: TokenCounter = token_counter
        self.context_policy: ContextPolicy = context_policy
        self.prompt: ExtractionRevision = prompt or extraction_revision()
        self.renderer: Renderer = renderer or extraction_renderer(self.prompt.version)
        self.profile: ModelProfile = ModelProfile(
            "context",
            context_policy.mode,
            context_policy.context_window,
            context_policy.output_limit,
            context_policy.service_tokens,
            context_policy.input_limit,
            context_policy.shared_context,
        )
        self.response_schema: type[
            RequirementsExtraction | ExtractiveInventory | ClassifiedInventory
        ] = (
            ClassifiedInventory
            if self.prompt.output == "requirements-8"
            else ExtractiveInventory
            if self.prompt.output in {"requirements-5", "requirements-6", "requirements-7"}
            else RequirementsInventory
            if self.prompt.output == "requirements-4"
            else RequirementsExtraction
        )
        self.schema: str = json.dumps(
            self.response_schema.model_json_schema(), sort_keys=True, separators=(",", ":")
        )

    def for_prompt_version(
        self, version: str, renderer: Renderer | None = None
    ) -> "ExtractionContextBuilder":
        if renderer is None:
            renderer = extraction_renderer(version)
        if version == self.prompt.version and renderer == self.renderer:
            return self
        return ExtractionContextBuilder(
            self.token_counter,
            self.context_policy,
            prompt=extraction_revision(version),
            renderer=renderer,
        )

    def messages(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
    ) -> tuple[StructuredMessage, ...]:
        bindings: dict[str, ContextFragment] = (
            source_selection_bindings(ContextPart("offered", fragments, (), 0))
            if self.response_schema in {ExtractiveInventory, ClassifiedInventory}
            else {f"f{index}": item for index, item in enumerate(fragments)}
        )
        payload: ContextPayload = ContextPayload(
            scope,
            [
                self.prompt_fragment(alias, item, primary_fragment_ids)
                for alias, item in bindings.items()
            ],
        )
        if (
            self.response_schema in {ExtractiveInventory, ClassifiedInventory}
            or self.prompt.fragments == FragmentFormat.PRIMARY
        ):
            payload = InventoryContextPayload(
                payload.analysis_scope,
                payload.fragments,
                [item.fragment_id for item in payload.fragments if not item.context_only],
            )
        body: dict[str, object] = asdict(payload)
        if self.prompt.fragments == FragmentFormat.LINES and (groups := line_groups(bindings)):
            body["line_groups"] = groups
        return (
            StructuredMessage(MessageRole.SYSTEM, self.prompt.text),
            StructuredMessage(MessageRole.USER, json.dumps(body, ensure_ascii=False)),
        )

    def prompt_fragment(
        self, alias: str, fragment: ContextFragment, primary: frozenset[str] | None
    ) -> PromptFragment:
        values: tuple[str, str, str, str, bool] = (
            alias,
            fragment.text,
            " | ".join(
                value for value in (fragment.locator.section, fragment.table_header) if value
            ),
            fragment.locator.path,
            primary is not None and str(fragment.fragment_id) not in primary,
        )
        if self.prompt.fragments not in {FragmentFormat.HEADING, FragmentFormat.LINES}:
            return PromptFragment(*values)
        heading: bool | None = (
            not contradicts_parser_heading(fragment)
            if fragment.locator.section
            and fragment.locator.kind in {LocatorKind.LINES, LocatorKind.PARAGRAPH}
            else None
        )
        return InventoryPromptFragment(*values, heading)

    def estimate(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
    ) -> int:
        return self.token_counter.count(
            token_messages(self.rendered(fragments, scope, primary_fragment_ids))
        )

    def rendered(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
    ) -> tuple[StructuredMessage, ...]:
        messages: tuple[StructuredMessage, ...] = self.messages(
            fragments, scope, primary_fragment_ids
        )
        return render_messages(
            StructuredRequest(messages, self.profile, renderer=self.renderer),
            self.response_schema,
            reserve_corrections=self.context_policy.correction_retries,
            include_native_schema=True,
        )

    def response_estimate(self, fragments: tuple[ContextFragment, ...]) -> int:
        if self.prompt.output == "requirements-8":
            return estimate_inventory_tokens(fragments, self.context_policy.response_expansion)
        return estimate_response_tokens(
            fragments, self.token_counter, self.context_policy.response_expansion
        )

    def fits(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
    ) -> bool:
        return self.split_reason(fragments, scope, primary_fragment_ids) is None

    def split_reason(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
    ) -> Literal["input", "output"] | None:
        policy: ContextPolicy = self.context_policy
        if self.estimate(fragments, scope, primary_fragment_ids) > policy.input_budget:
            return "input"
        if self.response_estimate(fragments) + policy.service_tokens > policy.output_limit:
            return "output"
        return None

    def split(self, fragment: ContextFragment, scope: str) -> list[ContextFragment]:
        pieces: list[ContextFragment] = []
        offset: int = 0
        while offset < len(fragment.text):
            best: int = self.longest_prefix(fragment, offset, scope)
            length: int = self.split_length(fragment.text, offset, best)
            pieces.append(self.slice(fragment, offset, length))
            offset += length
        return pieces

    def longest_prefix(self, fragment: ContextFragment, offset: int, scope: str) -> int:
        low: int = 1
        high: int = min(128, len(fragment.text) - offset)
        while high < len(fragment.text) - offset and self.fits(
            (self.slice(fragment, offset, high),), scope
        ):
            high = min(high * 2, len(fragment.text) - offset)
        best: int = 0
        while low <= high:
            middle: int = (low + high) // 2
            if self.fits((self.slice(fragment, offset, middle),), scope):
                best, low = middle, middle + 1
            else:
                high = middle - 1
        if best == 0:
            raise ContextTooLarge("schema_prompt_output_exceed_context")
        return best

    @staticmethod
    def split_length(text: str, offset: int, maximum: int) -> int:
        boundaries: list[int] = []
        delimiter: str
        for delimiter in ("\n", "; "):
            index: int = text.rfind(delimiter, offset, offset + maximum)
            if index >= offset:
                boundaries.append(index + len(delimiter))
        if boundaries:
            return max(boundaries) - offset
        space: int = text.rfind(" ", offset, offset + maximum)
        return space - offset + 1 if space > offset else maximum

    @staticmethod
    def slice(fragment: ContextFragment, offset: int, length: int) -> ContextFragment:
        return ContextFragment(
            fragment.file_id,
            fragment.version_id,
            fragment.sha256,
            fragment.fragment_id,
            fragment.locator,
            fragment.text[offset : offset + length],
            fragment.offset + offset,
            fragment.total_length,
            fragment.table_header,
        )

    def build(self, documents: tuple[ParsedDocument, ...], scope: str) -> ContextPack:
        if not documents or not self.fits((), scope):
            raise ContextTooLarge("schema_prompt_output_exceed_context")
        pieces: list[ContextFragment] = self.pieces(documents, scope)
        groups: list[ExtractionWindow] = self.groups(pieces, scope)
        if not groups:
            raise ContextTooLarge("no_text_fragments")
        structural_ids: frozenset[str] = frozenset(
            identifier for document in documents for identifier in structural_fragment_ids(document)
        )
        parts: tuple[ContextPart, ...] = tuple(
            self.part(group.fragments, scope, structural_ids, group.primary_fragment_ids)
            for group in groups
        )
        identity: str = context_digest(
            documents,
            parts,
            scope,
            self.schema,
            self.context_policy,
            ContextRendering(self.prompt, self.rendered((), scope), self.renderer),
        )
        warnings: tuple[str, ...] = tuple(warning for doc in documents for warning in doc.warnings)
        if len(parts) > 1:
            warnings = (*warnings, CoverageWarning.CROSS_PART_REVIEW.value)
        return ContextPack(
            identity,
            parts,
            sum(len(document.fragments) for document in documents),
            warnings,
        )

    def pieces(self, documents: tuple[ParsedDocument, ...], scope: str) -> list[ContextFragment]:
        pieces: list[ContextFragment] = []
        document: ParsedDocument
        fragment: DocumentFragment
        for document in documents:
            separator_ids: frozenset[str] = separator_fragment_ids(document)
            for fragment in document.fragments:
                if str(fragment.fragment_id) in separator_ids:
                    continue
                source: ContextFragment = ContextFragment(
                    document.file_id,
                    document.version_id,
                    document.sha256,
                    fragment.fragment_id,
                    fragment.locator,
                    fragment.text,
                    0,
                    len(fragment.text),
                    table_header(document, fragment),
                )
                pieces.append(source)
        if self.prompt.output == "requirements-8" and self.fits(tuple(pieces), scope):
            return pieces
        return [
            item
            for source in pieces
            for item in ([source] if self.fits((source,), scope) else self.split(source, scope))
        ]

    def groups(self, pieces: list[ContextFragment], scope: str) -> list[ExtractionWindow]:
        groups: list[ExtractionWindow] = []
        _version_id: UUID
        document_pieces: Iterator[ContextFragment]
        for _version_id, document_pieces in groupby(pieces, key=lambda item: item.version_id):
            remaining: tuple[ContextFragment, ...] = tuple(document_pieces)
            if remaining and self.fits(remaining, scope):
                groups.append(ExtractionWindow(remaining, remaining))
                continue
            offset: int = 0
            while offset < len(remaining):
                length: int = self.group_length(remaining, offset, scope)
                window: ExtractionWindow = self.boundary_window(remaining, offset, length, scope)
                groups.append(window)
                offset += len(window.primary_fragments)
        return groups

    def boundary_window(
        self, pieces: tuple[ContextFragment, ...], offset: int, maximum: int, scope: str
    ) -> ExtractionWindow:
        # Neighboring original fragments complete wrapped statements without
        # assigning their candidates or coverage to this window. Slices of the
        # same original retain the existing non-overlapping handling.
        length: int
        for length in range(maximum, 0, -1):
            primary: tuple[ContextFragment, ...] = pieces[offset : offset + length]
            start: int = offset - int(
                offset > 0 and pieces[offset - 1].fragment_id != primary[0].fragment_id
            )
            end: int = offset + length
            end += int(end < len(pieces) and pieces[end].fragment_id != primary[-1].fragment_id)
            expanded: tuple[ContextFragment, ...] = pieces[start:end]
            if self.fits(expanded, scope, frozenset(str(item.fragment_id) for item in primary)):
                return ExtractionWindow(expanded, primary)
        # A source that fills the budget alone must still make forward progress.
        primary = pieces[offset : offset + maximum]
        return ExtractionWindow(primary, primary)

    def group_length(self, pieces: tuple[ContextFragment, ...], offset: int, scope: str) -> int:
        # Grow geometrically rather than tokenize every growing prefix. The final
        # candidate is always measured by the same exact input/output checks.
        available: int = len(pieces) - offset
        best: int = 1
        high: int = min(2, available)
        while self.fits(pieces[offset : offset + high], scope):
            best = high
            if high == available:
                return best
            high = min(high * 2, available)
        low: int = best + 1
        high -= 1
        while low <= high:
            middle: int = (low + high) // 2
            if self.fits(pieces[offset : offset + middle], scope):
                best, low = middle, middle + 1
            else:
                high = middle - 1
        return best

    def part(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        structural_ids: frozenset[str] = frozenset(),
        primary_fragment_ids: frozenset[str] | None = None,
    ) -> ContextPart:
        return ContextPart(
            part_digest(fragments, primary_fragment_ids),
            fragments,
            self.messages(fragments, scope, primary_fragment_ids),
            self.estimate(fragments, scope, primary_fragment_ids),
            structural_ids.intersection(str(fragment.fragment_id) for fragment in fragments),
            primary_fragment_ids,
            self.prompt.output,
            self.renderer,
        )
