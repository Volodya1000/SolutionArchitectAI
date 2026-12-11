from dataclasses import replace
from uuid import UUID

import pytest

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    SourceUnit,
    SourceUnitKind,
)
from solution_architect_ai.application.internal.context.source_units import detect_source_units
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
