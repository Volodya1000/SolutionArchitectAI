"""Conservative provenance relations over unchanged parser fragments."""

import re
from hashlib import sha256
from typing import Final

from solution_architect_ai.application.internal.context.context_identity import part_digest
from solution_architect_ai.application.internal.context.context_models import (
    SOURCE_UNIT_POLICY_VERSION,
    ContextFragment,
    SourceUnit,
    SourceUnitKind,
)
from solution_architect_ai.domain.documents import LocatorKind

_COLUMN_GAP: Final[re.Pattern[str]] = re.compile(r" {4,}")
_LIST_ITEM: Final[re.Pattern[str]] = re.compile(
    r"(?:[-*+•]|(?:[0-9]+|[a-zA-Z\u0430-\u044f\u0410-\u042f]|[IVXLCDMivxlcdm]+)[.)])\s"
)
_PAGE_PATH: Final[re.Pattern[str]] = re.compile(r"page/([1-9][0-9]{0,8})/line/([1-9][0-9]{0,8})")
_TABLE_PATH: Final[re.Pattern[str]] = re.compile(
    r"body/block/[1-9][0-9]{0,8}"
    r"(?:/row/[1-9][0-9]{0,8}/cell/[1-9][0-9]{0,8}/block/[1-9][0-9]{0,8})+"
)


def source_identity(fragment: ContextFragment) -> tuple[str, str, str]:
    return str(fragment.file_id), str(fragment.version_id), fragment.sha256


def physical_line(fragment: ContextFragment) -> tuple[int, int] | None:
    match: re.Match[str] | None = _PAGE_PATH.fullmatch(fragment.locator.path)
    if fragment.locator.kind != LocatorKind.PAGE or match is None:
        return None
    page: int = int(match[1])
    line: int = int(match[2])
    return (
        (page, line)
        if page > 0 and line > 0 and page == fragment.locator.start == fragment.locator.end
        else None
    )


def table_row_path(fragment: ContextFragment) -> str | None:
    if (
        fragment.locator.kind != LocatorKind.TABLE_CELL
        or _TABLE_PATH.fullmatch(fragment.locator.path) is None
    ):
        return None
    # The outer row is an explicit parent of its cells and their nested content.
    prefix: str
    suffix: str
    prefix, _separator, suffix = fragment.locator.path.partition("/row/")
    segments: list[str] = suffix.split("/")
    if len(segments) < 3 or segments[1] != "cell":
        return None
    row: str = segments[0]
    cell: str = segments[2]
    return (
        f"{prefix}/row/{row}"
        if row.isdecimal() and cell.isdecimal() and int(row) > 0 and int(cell) > 0
        else None
    )


def ambiguous_layout_text(text: str) -> bool:
    return (
        any(character.isspace() and character != " " for character in text)
        or _LIST_ITEM.match(text.lstrip(" ")) is not None
        or text.lstrip(" ").startswith(("```", "~~~", ">", "#", "{", "}"))
    )


def layout_gap(fragment: ContextFragment) -> tuple[int, int] | None:
    if (
        physical_line(fragment) is None
        or fragment.text != fragment.text.lstrip()
        or ambiguous_layout_text(fragment.text)
    ):
        return None
    gap: re.Match[str] | None = _COLUMN_GAP.search(fragment.text)
    if gap is None:
        return None
    label: str = fragment.text[: gap.start()]
    body: str = fragment.text[gap.end() :]
    if (
        not label
        or len(label) > 32
        or any(character.isspace() for character in label)
        or not body
        or _COLUMN_GAP.search(body) is not None
    ):
        return None
    return gap.start(), gap.end()


def adjacent_lines(previous: ContextFragment, current: ContextFragment) -> bool:
    before: tuple[int, int] | None = physical_line(previous)
    after: tuple[int, int] | None = physical_line(current)
    return (
        before is not None
        and after == (before[0], before[1] + 1)
        and source_identity(previous) == source_identity(current)
        and previous.locator.section == current.locator.section
    )


def continuation_indent(fragment: ContextFragment, gap: tuple[int, int]) -> int | None:
    indent: int = len(fragment.text) - len(fragment.text.lstrip(" "))
    body: str = fragment.text[indent:]
    if (
        gap[0] < indent <= gap[1]
        and body
        and _COLUMN_GAP.search(body) is None
        and not ambiguous_layout_text(fragment.text)
    ):
        return indent
    return None


def layout_block_length(
    fragments: tuple[ContextFragment, ...], offset: int, gap: tuple[int, int]
) -> tuple[int, str | None]:
    end: int = offset + 1
    indent: int | None = None
    while end < len(fragments) and adjacent_lines(fragments[end - 1], fragments[end]):
        current: ContextFragment = fragments[end]
        if current.text == current.text.lstrip():
            break
        current_indent: int | None = continuation_indent(current, gap)
        if current_indent is None or (indent is not None and current_indent != indent):
            return 1, "ambiguous_layout_continuation"
        indent = current_indent
        end += 1
    return end - offset, None


def make_source_unit(
    kind: SourceUnitKind, fragments: tuple[ContextFragment, ...], diagnostic: str | None = None
) -> SourceUnit:
    identity: str = (
        f"{SOURCE_UNIT_POLICY_VERSION}:{kind}:{source_identity(fragments[0])}:"
        f"{part_digest(fragments)}"
    )
    return SourceUnit(sha256(identity.encode()).hexdigest(), kind, fragments, diagnostic)


def detect_source_units(fragments: tuple[ContextFragment, ...]) -> tuple[SourceUnit, ...]:
    result: list[SourceUnit] = []
    offset: int = 0
    while offset < len(fragments):
        unit: SourceUnit = detect_source_unit(fragments, offset)
        result.append(unit)
        offset += len(unit.fragments)
    return tuple(result)


def detect_source_unit(fragments: tuple[ContextFragment, ...], offset: int) -> SourceUnit:
    first: ContextFragment = fragments[offset]
    row: str | None = table_row_path(first)
    if row is not None:
        length: int = table_row_length(fragments, offset, row)
        return make_source_unit(SourceUnitKind.TABLE_ROW, fragments[offset : offset + length])
    gap: tuple[int, int] | None = layout_gap(first)
    if gap is not None:
        diagnostic: str | None
        length, diagnostic = layout_block_length(fragments, offset, gap)
        if length > 1:
            return make_source_unit(
                SourceUnitKind.LAYOUT_BLOCK, fragments[offset : offset + length]
            )
        return make_source_unit(
            SourceUnitKind.FRAGMENT, (first,), diagnostic or "layout_anchor_without_continuation"
        )
    diagnostic = fallback_diagnostic(first)
    return make_source_unit(SourceUnitKind.FRAGMENT, (first,), diagnostic)


def fallback_diagnostic(fragment: ContextFragment) -> str | None:
    if fragment.locator.kind == LocatorKind.TABLE_CELL:
        return "unclassified_table_path"
    if physical_line(fragment) is None:
        return None
    if fragment.text != fragment.text.lstrip():
        return "unclassified_layout_indent"
    return "unclassified_layout_columns" if _COLUMN_GAP.search(fragment.text) is not None else None


def table_row_length(fragments: tuple[ContextFragment, ...], offset: int, row: str) -> int:
    end: int = offset + 1
    while end < len(fragments) and table_row_path(fragments[end]) == row:
        if source_identity(fragments[offset]) != source_identity(fragments[end]):
            break
        end += 1
    return end - offset
