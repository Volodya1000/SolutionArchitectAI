import json
from collections import Counter
from dataclasses import asdict, replace
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.agents.extraction_result_mapper import verify_result
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPack,
    ContextPart,
    ContextPolicy,
    ContextSourceUnit,
    SourceSelection,
    SourceUnitKind,
)
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.context.extraction.source_unit_manifest import (
    SourceBinding,
    SourceRequestManifest,
    SourceUnitManifest,
    source_unit_manifest,
    validate_source_unit_manifest,
)
from solution_architect_ai.application.internal.context.extraction.source_unit_views import (
    SourceUnitCatalog,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.parsers.pdf_parser import page_fragments

POLICY: Final[ContextPolicy] = ContextPolicy(12288, 6912, 256, StructuredMode.JSON_TEXT, 2)


def layout_document(lines: list[str], *, page: int = 1) -> ParsedDocument:
    text: str = "\n".join(lines)
    version: UUID = UUID(int=2)
    return ParsedDocument(
        UUID(int=1),
        version,
        "a" * 64,
        "documents-v1",
        text,
        tuple(page_fragments(version, page, text)),
    )


def wrapped_table() -> tuple[ParsedDocument, frozenset[str]]:
    lines: list[str] = ["CODE       Условие"]
    lines.extend(
        f"AX-{index:02}       Независимое условие: сохранить исходное значение и сообщить результат обработки оператору."
        for index in range(20)
    )
    start: int = len(lines)
    lines.extend(
        [
            "ZX-72       Сохранять записи за последние десять суток по календарю источника.",
            "            Начало новых суток закрывает доступ к устаревшим записям.",
            "            Удаление из рабочего хранилища завершается до согласованного времени.",
            "            Повторная доставка устаревшей записи отклоняется.",
            "            Восстановление завершается очисткой до открытия доступа.",
            "            Дубликат по исходному номеру не добавляется повторно.",
            "            Дату записи определяет исходная система.",
        ]
    )
    end: int = len(lines)
    lines.extend(
        f"BY-{index:02}       Следующее независимое условие: проверить значение и вернуть состояние внешнему потребителю."
        for index in range(12)
    )
    source: ParsedDocument = layout_document(lines)
    return source, frozenset(str(fragment.fragment_id) for fragment in source.fragments[start:end])


def test_whole_hanging_layout_unit_is_primary_in_one_window_when_it_fits() -> None:
    source: ParsedDocument
    identifiers: frozenset[str]
    source, identifiers = wrapped_table()
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    pack: ContextPack = builder.build((source,), "")

    assert any(identifiers <= (part.primary_fragment_ids or frozenset()) for part in pack.parts)
    assert Counter(
        str(fragment.fragment_id)
        for part in pack.parts
        for fragment in part.fragments
        if part.owns_source(str(fragment.fragment_id))
    ) == Counter(str(fragment.fragment_id) for fragment in source.fragments)
    assert all(
        builder.fits(part.fragments, "", part.primary_fragment_ids, part.source_units)
        for part in pack.parts
    )
    assert {
        fragment.fragment_id: (fragment.text, fragment.locator) for fragment in source.fragments
    } == {
        fragment.fragment_id: (fragment.text, fragment.locator)
        for part in pack.parts
        for fragment in part.fragments
    }


def test_selected_boundary_projects_full_unit_membership_without_hidden_sources() -> None:
    source: ParsedDocument = layout_document(
        ["ZX-72       First clause.", *["            More clause content." for _index in range(6)]]
    )
    identifiers: list[str] = [str(fragment.fragment_id) for fragment in source.fragments]
    selection: SourceSelection = SourceSelection(
        frozenset(identifiers[1:3]), frozenset(identifiers[:1])
    )
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    pack: ContextPack = builder.build((source,), "", selection)

    assert len(pack.parts) == 1
    part: ContextPart = pack.parts[0]
    assert [str(fragment.fragment_id) for fragment in part.fragments] == identifiers[:3]
    assert part.primary_fragment_ids == selection.primary_fragment_ids
    assert part.source_units == (
        ContextSourceUnit(
            SourceUnitKind.LAYOUT_BLOCK, ("f0", "f1", "f2"), False, 4, 0, "partial_unit_context"
        ),
    )
    assert len(pack.source_units) == 1
    assert pack.source_units[0].fragments == builder.source_fragments((source,))
    assert part.token_estimate == builder.estimate(
        part.fragments, "", part.primary_fragment_ids, part.source_units
    )
    assert pack.total_fragments == 2


def test_oversized_unit_preserves_exact_primary_spans_and_reports_partial_membership() -> None:
    source: ParsedDocument = layout_document(
        [
            "ZX-72       First clause.",
            "            " + "long original content; " * 700,
            "            Last clause.",
        ]
    )
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    pack: ContextPack = builder.build((source,), "")

    assert len(pack.parts) > 1
    assert len(pack.source_units) == 1
    assert pack.source_units[0].oversized
    spans: dict[UUID, list[ContextFragment]] = {}
    part: ContextPart
    for part in pack.parts:
        assert len({fragment.fragment_id for fragment in part.fragments}) == len(part.fragments)
        assert builder.fits(part.fragments, "", part.primary_fragment_ids, part.source_units)
        assert part.token_estimate == builder.estimate(
            part.fragments, "", part.primary_fragment_ids, part.source_units
        )
        assert all(
            not unit.complete and unit.partial_reason == "oversized_unit"
            for unit in part.source_units
        )
        for fragment in part.fragments:
            if part.owns_source(str(fragment.fragment_id)):
                spans.setdefault(fragment.fragment_id, []).append(fragment)
    original: ContextFragment
    for original in builder.source_fragments((source,)):
        pieces: list[ContextFragment] = sorted(
            spans[original.fragment_id], key=lambda item: item.offset
        )
        assert "".join(piece.text for piece in pieces) == original.text
        assert [piece.offset for piece in pieces] == [
            sum(len(item.text) for item in pieces[:index]) for index in range(len(pieces))
        ]
    results: list[PartResult] = [
        verify_result(RequirementsExtraction(requirements=[], gaps=[], contradictions=[]), part)
        for part in pack.parts
    ]
    assert Counter(
        identifier for result in results for identifier in result.fragment_ids
    ) == Counter(str(fragment.fragment_id) for fragment in source.fragments)


def test_unit_manifest_reconstructs_actual_aliases_spans_roles_and_rendered_metadata() -> None:
    source: ParsedDocument
    identifiers: frozenset[str]
    source, identifiers = wrapped_table()
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    pack: ContextPack = builder.build((source,), "")
    manifest: SourceUnitManifest = source_unit_manifest(pack, POLICY)
    reconstructed: SourceUnitManifest = source_unit_manifest(builder.build((source,), ""), POLICY)
    validate_source_unit_manifest(manifest, reconstructed)
    assert manifest == reconstructed
    assert tuple(
        fragment for unit in manifest.units for fragment in unit.fragments
    ) == builder.source_fragments((source,))
    request: SourceRequestManifest
    for request, part in zip(manifest.requests, pack.parts, strict=True):
        payload: dict[str, object] = json.loads(part.messages[-1].content)
        assert payload["source_units"] == json.loads(
            json.dumps([asdict(unit) for unit in request.units])
        )
        assert payload["fragments"] == [
            {
                "fragment_id": binding.alias,
                "text": binding.source.text,
                "section": "",
                "path": binding.source.locator.path,
                "context_only": binding.context_only,
            }
            for binding in request.sources
        ]
        assert request.part_id == part.id
        assert (
            frozenset(
                str(binding.source.fragment_id)
                for binding in request.sources
                if not binding.context_only
            )
            == part.primary_fragment_ids
        )
    assert any(identifiers <= (part.primary_fragment_ids or frozenset()) for part in pack.parts)
    damaged: SourceBinding = replace(
        manifest.requests[0].sources[0],
        source=replace(manifest.requests[0].sources[0].source, offset=1),
    )
    changed_request: SourceRequestManifest = replace(
        manifest.requests[0], sources=(damaged, *manifest.requests[0].sources[1:])
    )
    invalid: SourceUnitManifest
    for invalid in (
        replace(manifest, policy_version="unknown"),
        replace(manifest, requests=(changed_request, *manifest.requests[1:])),
        replace(manifest, policy=replace(POLICY, correction_retries=1)),
    ):
        with pytest.raises(Conflict, match="source_unit_manifest_changed"):
            validate_source_unit_manifest(invalid, reconstructed)


def test_membership_never_verifies_a_quote_joined_across_raw_fragment_aliases() -> None:
    source: ParsedDocument = layout_document(
        ["ZX-72       Retain records;", "            except expired records."]
    )
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    part: ContextPart = builder.build((source,), "").parts[0]
    assert part.source_units[0].complete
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


@pytest.mark.parametrize("reason", ["unknown", "overlap", "foreign_context", "duplicate"])
def test_selection_rejects_ambiguous_or_out_of_scope_source_membership(reason: str) -> None:
    source: ParsedDocument = layout_document(["Original statement."])
    other: ParsedDocument = replace(
        layout_document(["Other statement."], page=2), file_id=UUID(int=3), version_id=UUID(int=4)
    )
    identifier: str = str(source.fragments[0].fragment_id)
    documents: tuple[ParsedDocument, ...] = (source, other)
    selection: SourceSelection = SourceSelection(frozenset({identifier}))
    match reason:
        case "unknown":
            selection = SourceSelection(frozenset({str(UUID(int=999))}))
        case "overlap":
            selection = SourceSelection(frozenset({identifier}), frozenset({identifier}))
        case "foreign_context":
            selection = SourceSelection(
                frozenset({identifier}), frozenset({str(other.fragments[0].fragment_id)})
            )
        case "duplicate":
            documents = (source, replace(other, fragments=source.fragments))
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    with pytest.raises(Conflict, match="source_selection_"):
        builder.build(documents, "", selection)


@pytest.mark.parametrize("damage", ["unknown", "file", "version", "locator", "offset", "text"])
def test_catalog_rejects_changed_or_unrecorded_source_slices(damage: str) -> None:
    source: ParsedDocument = layout_document(
        ["ZX-72       Original clause.", "            Original continuation."]
    )
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    pack: ContextPack = builder.build((source,), "")
    catalog: SourceUnitCatalog = SourceUnitCatalog(pack.source_units)
    original: ContextFragment = pack.source_units[0].fragments[0]
    changed: ContextFragment = original
    match damage:
        case "unknown":
            changed = replace(original, fragment_id=UUID(int=999))
        case "file":
            changed = replace(original, file_id=UUID(int=999))
        case "version":
            changed = replace(original, version_id=UUID(int=999))
        case "locator":
            changed = replace(original, locator=replace(original.locator, section="Changed"))
        case "offset":
            changed = replace(original, offset=1)
        case "text":
            changed = replace(original, text="Different text.")
    with pytest.raises(Conflict, match="source_unit_manifest_changed"):
        catalog.views((changed,))
    partial: ContextFragment = builder.slice(original, 1, 5)
    assert catalog.views((partial,)) == (
        ContextSourceUnit(
            SourceUnitKind.LAYOUT_BLOCK, ("f0",), False, 1, 1, "partial_unit_context"
        ),
    )


def test_full_derived_manifest_changes_plan_identity_even_outside_selected_sources() -> None:
    source: ParsedDocument = layout_document(
        ["Selected condition.", "Unselected independent statement."]
    )
    selection: SourceSelection = SourceSelection(frozenset({str(source.fragments[0].fragment_id)}))
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    original: ContextPack = builder.build((source,), "", selection)
    changed: ParsedDocument = replace(
        source,
        fragments=(
            source.fragments[0],
            replace(
                source.fragments[1],
                locator=replace(source.fragments[1].locator, section="New section"),
            ),
        ),
    )
    updated: ContextPack = builder.build((changed,), "", selection)
    assert original.parts[0].fragments == updated.parts[0].fragments
    assert original.parts[0].messages == updated.parts[0].messages
    assert original.parts[0].id != updated.parts[0].id
    assert original.digest != updated.digest
    with pytest.raises(Conflict, match="source_unit_manifest_changed"):
        validate_source_unit_manifest(
            source_unit_manifest(original, POLICY), source_unit_manifest(updated, POLICY)
        )
