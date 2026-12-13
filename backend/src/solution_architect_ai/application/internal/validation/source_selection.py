from dataclasses import replace

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.requirements import EvidenceStatus


def bind_source_selection(
    identifiers: list[str],
    part: ContextPart,
    *,
    bindings: dict[str, ContextFragment] | None = None,
    coalesce_adjacent: bool = False,
) -> list[Evidence]:
    """Bind exact offered ranges in source order; never search for similar text."""
    available: dict[str, ContextFragment] = (
        bindings if bindings is not None else source_selection_bindings(part)
    )
    unavailable: str | None = next((item for item in identifiers if item not in available), None)
    if unavailable is not None:
        raise EvidenceValidationFailure(
            "source_fragment_ids",
            "unavailable source selection",
            SourceRef(
                file_id=None,
                version_id=None,
                sha256=None,
                fragment_id=unavailable,
                locator=None,
                quote="",
                status=EvidenceStatus.UNVERIFIED,
                reason="fragment_not_in_context",
            ),
        )
    selected: list[ContextFragment] = [
        fragment for alias, fragment in available.items() if alias in identifiers
    ]
    verified: list[Evidence] = [bind_source_fragment(fragment, part) for fragment in selected]
    if not coalesce_adjacent:
        return verified
    spans: list[ContextFragment] = []
    for fragment in selected:
        if (
            spans
            and fragment.offset == spans[-1].offset + len(spans[-1].text)
            and replace(spans[-1], offset=fragment.offset, text=fragment.text) == fragment
        ):
            spans[-1] = replace(spans[-1], text=spans[-1].text + fragment.text)
        else:
            spans.append(fragment)
    return [bind_source_fragment(fragment, part) for fragment in spans]


def bind_source_fragment(fragment: ContextFragment, part: ContextPart) -> Evidence:
    if not any(fragment_range_matches(fragment, parent) for parent in part.fragments):
        raise EvidenceValidationFailure(
            "source_fragment_ids", "invalid source identity, bounds or text"
        )
    item: Evidence = Evidence(fragment_id=str(fragment.fragment_id), quote=fragment.text)
    expected: SourceRef = SourceRef(
        file_id=fragment.file_id,
        version_id=fragment.version_id,
        sha256=fragment.sha256,
        fragment_id=str(fragment.fragment_id),
        quote=fragment.text,
        locator=LocatorView(
            kind=fragment.locator.kind.value,
            start=fragment.locator.start,
            end=fragment.locator.end,
            section=fragment.locator.section,
            path=fragment.locator.path,
        ),
        status=EvidenceStatus.VERIFIED,
        reason=None,
    )
    if verify_evidence(item, part) != expected:
        raise EvidenceValidationFailure(
            "source_fragment_ids", "invalid source identity, bounds or text"
        )
    return item


def fragment_range_matches(selected: ContextFragment, parent: ContextFragment) -> bool:
    offset: int = selected.offset - parent.offset
    return (
        (
            selected.file_id,
            selected.version_id,
            selected.sha256,
            selected.fragment_id,
            selected.locator,
            selected.total_length,
        )
        == (
            parent.file_id,
            parent.version_id,
            parent.sha256,
            parent.fragment_id,
            parent.locator,
            parent.total_length,
        )
        and offset >= 0
        and offset + len(selected.text) <= len(parent.text)
        and parent.text[offset : offset + len(selected.text)] == selected.text
    )
