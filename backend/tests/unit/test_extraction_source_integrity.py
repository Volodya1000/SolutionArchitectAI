"""Source integrity regressions adapted from PR #72 without its SourceUnit implementation."""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from typing import Final
from uuid import UUID

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.agents.extraction_result_mapper import verify_result
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPack,
    ContextPart,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.context_payload import ContextPayload
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.infrastructure.parsers.pdf_parser import page_fragments


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) + 12 for message in messages)


PAYLOAD: Final[TypeAdapter[ContextPayload]] = TypeAdapter(ContextPayload)


def source_document(lines: tuple[str, ...]) -> ParsedDocument:
    text: str = "\n".join(lines)
    return ParsedDocument(
        UUID(int=1),
        UUID(int=2),
        "a" * 64,
        "documents-v1",
        text,
        tuple(page_fragments(UUID(int=2), 1, text)),
    )


def test_oversized_source_preserves_exact_primary_spans_and_counts_completion_once() -> None:
    source: ParsedDocument = source_document(
        ("First clause.", "long raw content; " * 700, "Last clause.")
    )
    original: ParsedDocument = deepcopy(source)
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        CharacterCounter(), ContextPolicy(12500, 512, 64)
    )
    pack: ContextPack = builder.build((source,), "")
    assert len(pack.parts) > 1
    spans: dict[UUID, list[ContextFragment]] = {}
    completed: list[str] = []
    for part in pack.parts:
        assert builder.fits(part.fragments, "", part.primary_fragment_ids)
        for fragment in part.fragments:
            if part.owns_source(str(fragment.fragment_id)):
                spans.setdefault(fragment.fragment_id, []).append(fragment)
        completed.extend(
            verify_result(
                RequirementsExtraction(requirements=[], gaps=[], contradictions=[]), part
            ).fragment_ids
        )
    for raw in source.fragments:
        pieces: list[ContextFragment] = sorted(spans[raw.fragment_id], key=lambda item: item.offset)
        assert "".join(piece.text for piece in pieces) == raw.text
        assert [piece.offset for piece in pieces] == [
            sum(len(item.text) for item in pieces[:index]) for index in range(len(pieces))
        ]
        assert all(
            piece.locator == raw.locator and piece.total_length == len(raw.text) for piece in pieces
        )
    assert Counter(completed) == Counter(str(raw.fragment_id) for raw in source.fragments)
    assert source == original


def test_quotes_cannot_be_joined_or_moved_between_raw_fragment_aliases() -> None:
    source: ParsedDocument = source_document(
        ("ZX-72       Retain records;", "            except expired records.")
    )
    part: ContextPart = (
        ExtractionContextBuilder(CharacterCounter(), ContextPolicy(20000, 4096, 64))
        .build((source,), "")
        .parts[0]
    )
    first: SourceRef = verify_evidence(
        Evidence(fragment_id="f0", quote=part.fragments[0].text), part
    )
    second: SourceRef = verify_evidence(
        Evidence(fragment_id="f1", quote=part.fragments[1].text), part
    )
    joined: SourceRef = verify_evidence(
        Evidence(fragment_id="f0", quote=part.fragments[0].text + "\n" + part.fragments[1].text),
        part,
    )
    misplaced: SourceRef = verify_evidence(
        Evidence(fragment_id="f0", quote=part.fragments[1].text), part
    )
    assert first.status == second.status == "verified"
    assert joined.status == misplaced.status == "unverified"
    assert joined.reason == misplaced.reason == "quote_not_in_context"


def test_actual_payload_aliases_keep_source_identity_and_primary_ownership() -> None:
    source: ParsedDocument = source_document(
        tuple(f"Clause {index}: " + "Retain the original value. " * 3 for index in range(8))
    )
    original: tuple[DocumentFragment, ...] = source.fragments
    pack: ContextPack = ExtractionContextBuilder(
        CharacterCounter(), ContextPolicy(20000, 700, 64)
    ).build((source,), "")
    owned: list[str] = []
    assert len(pack.parts) > 1
    for part in pack.parts:
        payload: ContextPayload = PAYLOAD.validate_json(part.messages[-1].content)
        part_owned: set[str] = set()
        for row in payload.fragments:
            index: int = int(row.fragment_id.split(":")[0][1:])
            fragment: ContextFragment = part.fragments[index]
            assert part.resolve_source_label(row.fragment_id) == str(fragment.fragment_id)
            assert row.text in fragment.text
            assert row.path == fragment.locator.path
            assert row.context_only == (not part.owns_source(row.fragment_id))
            if not row.context_only:
                part_owned.add(part.resolve_source_label(row.fragment_id))
        for index, fragment in enumerate(part.fragments):
            assert (
                "".join(
                    row.text
                    for row in payload.fragments
                    if row.fragment_id.split(":")[0] == f"f{index}"
                )
                == fragment.text
            )
        assert len({row.fragment_id for row in payload.fragments}) == len(payload.fragments)
        owned.extend(sorted(part_owned))
    assert Counter(owned) == Counter(str(fragment.fragment_id) for fragment in original)
    assert source.fragments == original


def test_identical_fragment_ids_and_quotes_from_different_versions_are_ambiguous() -> None:
    source: ParsedDocument = source_document(("Доступ к API запрещён.",))
    part: ContextPart = (
        ExtractionContextBuilder(CharacterCounter(), ContextPolicy(20000, 4096, 64))
        .build((source,), "")
        .parts[0]
    )
    first: ContextFragment = part.fragments[0]
    other: ContextFragment = replace(first, version_id=UUID(int=42))
    mixed: ContextPart = replace(part, fragments=(first, other))
    result: SourceRef = verify_evidence(
        Evidence(fragment_id=str(first.fragment_id), quote=first.text), mixed
    )
    assert result.status == "unverified"
    assert result.version_id is None
    assert result.reason == "ambiguous_source"
