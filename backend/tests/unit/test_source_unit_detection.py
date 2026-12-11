from dataclasses import replace
from uuid import UUID

import pytest

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    SourceUnit,
    SourceUnitKind,
)
from solution_architect_ai.application.internal.context.extraction.source_units import (
    detect_source_units,
)
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator


def source_line(text: str, line: int, *, page: int = 1) -> ContextFragment:
    return ContextFragment(
        UUID(int=1),
        UUID(int=2),
        "a" * 64,
        UUID(int=line + page * 100),
        SourceLocator(LocatorKind.PAGE, page, page, path=f"page/{page}/line/{line}"),
        text,
        0,
        len(text),
    )


@pytest.mark.parametrize("body_column", [12, 42])
def test_layout_block_membership_uses_physical_continuations_not_record_wording(
    body_column: int,
) -> None:
    indent: int = 12 if body_column == 12 else 31
    originals: tuple[ContextFragment, ...] = (
        source_line("ZX-72" + " " * (body_column - 5) + "Keep the original record.", 1),
        source_line(" " * indent + "Retain its independent exception.", 2),
        source_line(" " * indent + "The source controls its effective date.", 3),
        source_line("Next independent block.", 4),
    )
    units: tuple[SourceUnit, ...] = detect_source_units(originals)
    assert [(unit.kind, len(unit.fragments)) for unit in units] == [
        (SourceUnitKind.LAYOUT_BLOCK, 3),
        (SourceUnitKind.FRAGMENT, 1),
    ]
    assert tuple(fragment for unit in units for fragment in unit.fragments) == originals


@pytest.mark.parametrize(
    "continuation",
    [
        "                Nested indentation.",
        "            - A nested list item.",
        "            Second     independent column.",
    ],
)
def test_ambiguous_layout_falls_back_without_invented_grouping(continuation: str) -> None:
    originals: tuple[ContextFragment, ...] = (
        source_line("ZX-72       Original block.", 1),
        source_line("            First continuation.", 2),
        source_line(continuation, 3),
    )
    units: tuple[SourceUnit, ...] = detect_source_units(originals)
    assert len(units) == 3
    assert all(unit.kind == SourceUnitKind.FRAGMENT for unit in units)
    assert units[0].diagnostic == "ambiguous_layout_continuation"


@pytest.mark.parametrize("boundary", ["gap", "page", "version", "file", "section"])
def test_layout_group_does_not_cross_source_or_physical_boundaries(boundary: str) -> None:
    first: ContextFragment = source_line("ZX-72       Original block.", 1)
    second: ContextFragment = source_line("            An unrelated continuation.", 2)
    match boundary:
        case "gap":
            second = source_line(second.text, 3)
        case "page":
            second = source_line(second.text, 2, page=2)
        case "version":
            second = replace(second, version_id=UUID(int=3))
        case "file":
            second = replace(second, file_id=UUID(int=3))
        case "section":
            second = replace(second, locator=replace(second.locator, section="Another section"))
    units: tuple[SourceUnit, ...] = detect_source_units((first, second))
    assert len(units) == 2
    assert all(unit.kind == SourceUnitKind.FRAGMENT for unit in units)


def test_explicit_table_row_keeps_different_column_provenance_without_text_joining() -> None:
    originals: tuple[ContextFragment, ...] = tuple(
        replace(
            source_line(text, index),
            locator=SourceLocator(
                LocatorKind.TABLE_CELL,
                1,
                1,
                section=f"column {index}",
                path=f"body/block/1/row/1/cell/{index}/block/1",
            ),
        )
        for index, text in enumerate(("ZX-72", "Whole original condition."), 1)
    )
    units: tuple[SourceUnit, ...] = detect_source_units(originals)
    assert len(units) == 1
    assert units[0].kind == SourceUnitKind.TABLE_ROW
    assert units[0].fragments == originals
    assert [fragment.locator.section for fragment in units[0].fragments] == ["column 1", "column 2"]


@pytest.mark.parametrize(
    "continuation",
    [
        "            a) A list item.",
        "            \u0430) A localized list item.",
        "            IV. A roman list item.",
        "            ```literal code fence",
        "            # Heading syntax",
        "            {code block}",
        "            Ordinary\tcolumn separation.",
        "            Nonbreaking\u00a0spacing.",
        "            Two    independent columns.",
    ],
)
def test_ambiguous_continuation_cues_do_not_create_a_layout_relation(continuation: str) -> None:
    units: tuple[SourceUnit, ...] = detect_source_units(
        (source_line("ZX-72       Initial content.", 1), source_line(continuation, 2))
    )
    assert len(units) == 2
    assert all(unit.kind == SourceUnitKind.FRAGMENT for unit in units)
    assert units[0].diagnostic == "ambiguous_layout_continuation"


@pytest.mark.parametrize(
    "path",
    [
        "page/01/line/1",
        "page/1/line/02",
        "page/1/line/\u0662",
        "page/1/line/0",
        "prefix/page/1/line/2",
        "page/2/line/2",
        "page/1/line/2/tail",
    ],
)
def test_unknown_or_noncanonical_physical_paths_cannot_join_a_layout_block(path: str) -> None:
    continuation: ContextFragment = source_line("            Independent content.", 2)
    continuation = replace(continuation, locator=replace(continuation.locator, path=path))
    units: tuple[SourceUnit, ...] = detect_source_units(
        (source_line("ZX-72       Original content.", 1), continuation)
    )
    assert len(units) == 2
    assert all(unit.kind == SourceUnitKind.FRAGMENT for unit in units)


@pytest.mark.parametrize(
    "path",
    [
        "row/1/cell/1",
        "other/row/1/cell/1/block/1",
        "body/block/1/row/1/cell/1",
        "body/block/1/row/01/cell/1/block/1",
        "body/block/1/row/1/cell/0/block/1",
        "body/block/1/row/1/cell/1/block/1/tail",
    ],
)
def test_unknown_table_paths_remain_distinct_uncertain_fragments(path: str) -> None:
    originals: tuple[ContextFragment, ...] = tuple(
        replace(
            source_line(text, index), locator=SourceLocator(LocatorKind.TABLE_CELL, 1, 1, path=path)
        )
        for index, text in enumerate(("A", "B"), 1)
    )
    units: tuple[SourceUnit, ...] = detect_source_units(originals)
    assert len(units) == 2
    assert all(
        unit.kind == SourceUnitKind.FRAGMENT and unit.diagnostic == "unclassified_table_path"
        for unit in units
    )


def test_prose_and_footer_without_layout_cues_remain_singletons() -> None:
    originals: tuple[ContextFragment, ...] = (
        source_line("A heading without a column cue", 1),
        source_line("    Its indented paragraph.", 2),
        source_line("Left column    right column    third column", 3),
        source_line("            A visually indented footer.", 8),
    )
    units: tuple[SourceUnit, ...] = detect_source_units(originals)
    assert len(units) == len(originals)
    assert all(unit.kind == SourceUnitKind.FRAGMENT for unit in units)
    assert tuple(fragment for unit in units for fragment in unit.fragments) == originals
