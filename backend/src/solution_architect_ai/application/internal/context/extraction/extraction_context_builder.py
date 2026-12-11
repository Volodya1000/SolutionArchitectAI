import json
from collections.abc import Iterator
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import groupby
from uuid import UUID

from solution_architect_ai.application.internal.context.context_errors import ContextTooLarge
from solution_architect_ai.application.internal.context.context_identity import (
    context_digest,
    part_digest,
)
from solution_architect_ai.application.internal.context.context_models import (
    SOURCE_UNIT_POLICY_VERSION,
    ContextFragment,
    ContextPack,
    ContextPart,
    ContextPolicy,
    ContextSourceUnit,
    ExtractionWindow,
    SourcePackingPlan,
    SourceSelection,
    SourceUnit,
)
from solution_architect_ai.application.internal.context.context_payload import (
    ContextPayload,
    PromptFragment,
)
from solution_architect_ai.application.internal.context.extraction.response_estimator import (
    estimate_response_tokens,
)
from solution_architect_ai.application.internal.context.extraction.source_unit_packing import (
    SourceUnitPacker,
    select_sources,
)
from solution_architect_ai.application.internal.context.extraction.source_unit_views import (
    SourceUnitCatalog,
)
from solution_architect_ai.application.internal.context.extraction.source_units import (
    detect_source_units,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.prompts.extraction_prompt import SYSTEM_PROMPT
from solution_architect_ai.application.internal.prompts.source_unit_prompt import (
    SOURCE_UNIT_INSTRUCTION,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    render_messages,
    token_messages,
)
from solution_architect_ai.application.internal.validation.markdown_structure import (
    separator_fragment_ids,
    structural_fragment_ids,
    table_header,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import TokenCounter
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import CoverageWarning


class ExtractionContextBuilder:
    def __init__(self, token_counter: TokenCounter, context_policy: ContextPolicy) -> None:
        self.token_counter: TokenCounter = token_counter
        self.context_policy: ContextPolicy = context_policy
        self.profile: ModelProfile = ModelProfile(
            "context",
            context_policy.mode,
            context_policy.context_window,
            context_policy.output_limit,
            context_policy.service_tokens,
        )
        self.schema: str = json.dumps(
            RequirementsExtraction.model_json_schema(), sort_keys=True, separators=(",", ":")
        )

    def messages(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
        source_units: tuple[ContextSourceUnit, ...] = (),
    ) -> tuple[StructuredMessage, ...]:
        payload: ContextPayload = ContextPayload(
            scope,
            [
                PromptFragment(
                    f"f{index}",
                    item.text,
                    " | ".join(
                        value for value in (item.locator.section, item.table_header) if value
                    ),
                    item.locator.path,
                    primary_fragment_ids is not None
                    and str(item.fragment_id) not in primary_fragment_ids,
                )
                for index, item in enumerate(fragments)
            ],
            list(source_units),
        )
        return (
            StructuredMessage(MessageRole.SYSTEM, SYSTEM_PROMPT + " " + SOURCE_UNIT_INSTRUCTION),
            StructuredMessage(MessageRole.USER, json.dumps(asdict(payload), ensure_ascii=False)),
        )

    def estimate(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
        source_units: tuple[ContextSourceUnit, ...] = (),
    ) -> int:
        return self.token_counter.count(
            token_messages(self.rendered(fragments, scope, primary_fragment_ids, source_units))
        )

    def rendered(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
        source_units: tuple[ContextSourceUnit, ...] = (),
    ) -> tuple[StructuredMessage, ...]:
        messages: tuple[StructuredMessage, ...] = self.messages(
            fragments, scope, primary_fragment_ids, source_units
        )
        return render_messages(
            StructuredRequest(messages, self.profile),
            RequirementsExtraction,
            reserve_corrections=self.context_policy.correction_retries,
            include_native_schema=True,
        )

    def response_estimate(self, fragments: tuple[ContextFragment, ...]) -> int:
        return estimate_response_tokens(fragments, self.token_counter)

    def fits(
        self,
        fragments: tuple[ContextFragment, ...],
        scope: str,
        primary_fragment_ids: frozenset[str] | None = None,
        source_units: tuple[ContextSourceUnit, ...] = (),
    ) -> bool:
        return (
            self.estimate(fragments, scope, primary_fragment_ids, source_units)
            <= self.context_policy.context_window
            - self.context_policy.output_limit
            - self.context_policy.service_tokens
            and self.response_estimate(fragments) + self.context_policy.service_tokens
            <= self.context_policy.output_limit
        )

    def split(
        self, fragment: ContextFragment, scope: str, catalog: SourceUnitCatalog | None = None
    ) -> list[ContextFragment]:
        pieces: list[ContextFragment] = []
        offset: int = 0
        while offset < len(fragment.text):
            best: int = self.longest_prefix(fragment, offset, scope, catalog)
            length: int = self.split_length(fragment.text, offset, best)
            pieces.append(self.slice(fragment, offset, length))
            offset += length
        return pieces

    def longest_prefix(
        self,
        fragment: ContextFragment,
        offset: int,
        scope: str,
        catalog: SourceUnitCatalog | None = None,
    ) -> int:
        low: int = 1
        high: int = min(128, len(fragment.text) - offset)
        while high < len(fragment.text) - offset and self.slice_fits(
            fragment, offset, high, scope, catalog
        ):
            high = min(high * 2, len(fragment.text) - offset)
        best: int = 0
        while low <= high:
            middle: int = (low + high) // 2
            if self.slice_fits(fragment, offset, middle, scope, catalog):
                best, low = middle, middle + 1
            else:
                high = middle - 1
        if best == 0:
            raise ContextTooLarge("schema_prompt_output_exceed_context")
        return best

    def slice_fits(
        self,
        fragment: ContextFragment,
        offset: int,
        length: int,
        scope: str,
        catalog: SourceUnitCatalog | None,
    ) -> bool:
        selected: tuple[ContextFragment, ...] = (self.slice(fragment, offset, length),)
        views: tuple[ContextSourceUnit, ...] = catalog.views(selected) if catalog else ()
        return self.fits(selected, scope, frozenset({str(fragment.fragment_id)}), views)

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

    def build(
        self,
        documents: tuple[ParsedDocument, ...],
        scope: str,
        selection: SourceSelection | None = None,
    ) -> ContextPack:
        if not documents or not self.fits((), scope):
            raise ContextTooLarge("schema_prompt_output_exceed_context")
        plan: SourcePackingPlan = self.plan_sources(documents, scope, selection)
        if not plan.windows:
            raise ContextTooLarge("no_text_fragments")
        structural_ids: frozenset[str] = frozenset(
            identifier for document in documents for identifier in structural_fragment_ids(document)
        )
        parts: tuple[ContextPart, ...] = tuple(
            self.part(group.fragments, scope, structural_ids, group.primary_fragment_ids, plan)
            for group in plan.windows
        )
        identity: str = context_digest(
            documents, parts, scope, self.schema, self.context_policy, self.rendered((), scope)
        )
        warnings: tuple[str, ...] = tuple(warning for doc in documents for warning in doc.warnings)
        if len(parts) > 1:
            warnings = (*warnings, CoverageWarning.CROSS_PART_REVIEW.value)
        return ContextPack(
            identity,
            parts,
            sum(len(document.fragments) for document in documents)
            if selection is None
            else len(selection.primary_fragment_ids),
            warnings,
            plan.units,
            plan.selection,
        )

    def source_fragments(
        self, documents: tuple[ParsedDocument, ...]
    ) -> tuple[ContextFragment, ...]:
        return tuple(
            ContextFragment(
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
            for document in documents
            for fragment in document.fragments
        )

    def plan_sources(
        self,
        documents: tuple[ParsedDocument, ...],
        scope: str,
        selection: SourceSelection | None,
    ) -> SourcePackingPlan:
        sources: tuple[ContextFragment, ...] = self.source_fragments(documents)
        excluded: frozenset[str] = frozenset(
            identifier for document in documents for identifier in separator_fragment_ids(document)
        )
        selected: SourceSelection = select_sources(sources, excluded, selection)
        detected: tuple[SourceUnit, ...] = detect_source_units(sources)
        initial: SourceUnitCatalog = SourceUnitCatalog(detected)
        units: tuple[SourceUnit, ...] = tuple(
            replace(
                unit,
                oversized=not self.fits(
                    unit.fragments,
                    scope,
                    frozenset(str(fragment.fragment_id) for fragment in unit.fragments),
                    initial.views(unit.fragments),
                ),
                diagnostic="excluded_markdown_separator"
                if all(str(fragment.fragment_id) in excluded for fragment in unit.fragments)
                else unit.diagnostic,
            )
            for unit in detected
        )
        catalog: SourceUnitCatalog = SourceUnitCatalog(units)
        packer: SourceUnitPacker = SourceUnitPacker(
            units,
            selected,
            lambda fragments, primary: self.fits(
                fragments, scope, primary, catalog.views(fragments)
            ),
            lambda fragment: self.split(fragment, scope, catalog),
        )
        windows: tuple[ExtractionWindow, ...] = tuple(packer.pack())
        identity: str = json.dumps(
            {
                "policy_version": SOURCE_UNIT_POLICY_VERSION,
                "policy": asdict(self.context_policy),
                "units": [asdict(unit) for unit in units],
                "selection": {
                    "primary": sorted(selected.primary_fragment_ids),
                    "context": sorted(selected.context_fragment_ids),
                },
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return SourcePackingPlan(units, windows, selected, sha256(identity.encode()).hexdigest())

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
                pieces.extend(
                    [source] if self.fits((source,), scope) else self.split(source, scope)
                )
        return pieces

    def groups(self, pieces: list[ContextFragment], scope: str) -> list[ExtractionWindow]:
        groups: list[ExtractionWindow] = []
        _version_id: UUID
        document_pieces: Iterator[ContextFragment]
        for _version_id, document_pieces in groupby(pieces, key=lambda item: item.version_id):
            remaining: tuple[ContextFragment, ...] = tuple(document_pieces)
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
        source_plan: SourcePackingPlan | None = None,
    ) -> ContextPart:
        views: tuple[ContextSourceUnit, ...] = (
            SourceUnitCatalog(source_plan.units).views(fragments) if source_plan else ()
        )
        unit_identity: str = (
            json.dumps((source_plan.digest, [asdict(view) for view in views]), sort_keys=True)
            if source_plan
            else ""
        )
        return ContextPart(
            part_digest(fragments, primary_fragment_ids, unit_identity),
            fragments,
            self.messages(fragments, scope, primary_fragment_ids, views),
            self.estimate(fragments, scope, primary_fragment_ids, views),
            structural_ids.intersection(str(fragment.fragment_id) for fragment in fragments),
            primary_fragment_ids,
            views,
        )
