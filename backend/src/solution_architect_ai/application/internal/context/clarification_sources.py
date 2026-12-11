from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


def canonical_fragments(fragments: tuple[ContextFragment, ...]) -> tuple[ContextFragment, ...]:
    """Reassemble identical source spans without borrowing text across source identities."""
    identities: dict[UUID, ContextFragment] = {}
    chunks: dict[UUID, set[tuple[int, str]]] = {}
    fragment: ContextFragment
    for fragment in fragments:
        identity: ContextFragment = replace(fragment, text="", offset=0)
        if fragment.fragment_id in identities and identities[fragment.fragment_id] != identity:
            raise StructuredGenerationFailure(
                StructuredErrorCode.EVIDENCE_INVALID,
                diagnostic="clarification_source_identity_conflict",
            )
        identities[fragment.fragment_id] = identity
        chunks.setdefault(fragment.fragment_id, set()).add((fragment.offset, fragment.text))
    return tuple(
        merge_source_chunks(identity, chunks[identifier])
        for identifier, identity in identities.items()
    )


def merge_source_chunks(identity: ContextFragment, chunks: set[tuple[int, str]]) -> ContextFragment:
    first_offset: int = min(offset for offset, _text in chunks)
    text: str = ""
    offset: int
    chunk: str
    for offset, chunk in sorted(chunks):
        relative: int = offset - first_offset
        overlap: int = min(len(text) - relative, len(chunk))
        if relative > len(text) or text[relative : relative + overlap] != chunk[:overlap]:
            raise StructuredGenerationFailure(
                StructuredErrorCode.EVIDENCE_INVALID,
                diagnostic="clarification_source_spans_inconsistent",
            )
        text += chunk[max(0, overlap) :]
    return replace(identity, text=text, offset=first_offset)


def source_pins_match(source: SourceRef, fragment: ContextFragment) -> bool:
    return (
        source.fragment_id == str(fragment.fragment_id)
        and source.file_id == fragment.file_id
        and source.version_id == fragment.version_id
        and source.sha256 == fragment.sha256
        and source.locator is not None
        and source.locator.model_dump()
        == {
            "kind": fragment.locator.kind.value,
            "start": fragment.locator.start,
            "end": fragment.locator.end,
            "section": fragment.locator.section,
            "path": fragment.locator.path,
        }
    )


def neighboring_fragments(
    complete: tuple[ContextFragment, ...], selected: tuple[ContextFragment, ...]
) -> tuple[ContextFragment, ...]:
    identifiers: set[UUID] = {fragment.fragment_id for fragment in selected}
    neighbors: dict[UUID, ContextFragment] = {}
    index: int
    fragment: ContextFragment
    for index, fragment in enumerate(complete):
        if fragment.fragment_id not in identifiers:
            continue
        neighbors.update(
            (neighbor.fragment_id, neighbor)
            for neighbor in adjacent_fragments(complete, index)
            if neighbor.fragment_id not in identifiers
        )
    return tuple(neighbors.values())


def adjacent_fragments(
    complete: tuple[ContextFragment, ...], index: int
) -> tuple[ContextFragment, ...]:
    primary: ContextFragment = complete[index]
    return tuple(
        neighbor
        for neighbor_index in (index + 1, index - 1)
        if 0 <= neighbor_index < len(complete)
        for neighbor in (complete[neighbor_index],)
        if (neighbor.file_id, neighbor.version_id, neighbor.sha256)
        == (primary.file_id, primary.version_id, primary.sha256)
    )
