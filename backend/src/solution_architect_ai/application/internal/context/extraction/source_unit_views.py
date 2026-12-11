from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextSourceUnit,
    SourceUnit,
)


def covers_original(original: ContextFragment, pieces: list[ContextFragment]) -> bool:
    expected: int = 0
    piece: ContextFragment
    for piece in sorted(set(pieces), key=lambda item: (item.offset, item.text)):
        if (
            replace(piece, text="", offset=0) != replace(original, text="", offset=0)
            or piece.offset != expected
            or piece.text != original.text[expected : expected + len(piece.text)]
        ):
            return False
        expected += len(piece.text)
    return expected == len(original.text)


def source_unit_views(
    fragments: tuple[ContextFragment, ...], units: tuple[SourceUnit, ...]
) -> tuple[ContextSourceUnit, ...]:
    represented: dict[UUID, list[ContextFragment]] = {}
    aliases: dict[UUID, list[str]] = {}
    index: int
    fragment: ContextFragment
    for index, fragment in enumerate(fragments):
        represented.setdefault(fragment.fragment_id, []).append(fragment)
        aliases.setdefault(fragment.fragment_id, []).append(f"f{index}")
    return tuple(
        view for unit in units if (view := unit_view(unit, represented, aliases)) is not None
    )


def unit_view(
    unit: SourceUnit,
    represented: dict[UUID, list[ContextFragment]],
    aliases: dict[UUID, list[str]],
) -> ContextSourceUnit | None:
    selected: list[ContextFragment] = [
        original for original in unit.fragments if original.fragment_id in represented
    ]
    if not selected:
        return None
    truncated: int = sum(
        not covers_original(original, represented[original.fragment_id]) for original in selected
    )
    if len(unit.fragments) == 1 and not truncated:
        return None
    missing: int = len(unit.fragments) - len(selected)
    complete: bool = not (missing or truncated)
    reason: str | None = (
        None if complete else "oversized_unit" if unit.oversized else "partial_unit_context"
    )
    return ContextSourceUnit(
        unit.kind,
        tuple(
            alias for original in unit.fragments for alias in aliases.get(original.fragment_id, [])
        ),
        complete,
        missing,
        truncated,
        reason,
    )


class SourceUnitCatalog:
    """Index the full provenance view once, never infer units from a clipped request."""

    def __init__(self, units: tuple[SourceUnit, ...]) -> None:
        self.units: tuple[SourceUnit, ...] = units
        self.by_fragment: dict[UUID, SourceUnit] = {
            fragment.fragment_id: unit for unit in units for fragment in unit.fragments
        }
        self.positions: dict[str, int] = {unit.id: index for index, unit in enumerate(units)}
        if len(self.by_fragment) != sum(len(unit.fragments) for unit in units) or len(
            self.positions
        ) != len(units):
            raise Conflict("source_unit_manifest_changed")

    def views(self, fragments: tuple[ContextFragment, ...]) -> tuple[ContextSourceUnit, ...]:
        fragment: ContextFragment
        for fragment in fragments:
            unit: SourceUnit | None = self.by_fragment.get(fragment.fragment_id)
            if unit is None:
                raise Conflict("source_unit_manifest_changed")
            original: ContextFragment = next(
                item for item in unit.fragments if item.fragment_id == fragment.fragment_id
            )
            if (
                replace(fragment, text="", offset=0) != replace(original, text="", offset=0)
                or fragment.offset < 0
                or not fragment.text
                or fragment.text
                != original.text[fragment.offset : fragment.offset + len(fragment.text)]
            ):
                raise Conflict("source_unit_manifest_changed")
        visible: dict[str, SourceUnit] = {
            self.by_fragment[fragment.fragment_id].id: self.by_fragment[fragment.fragment_id]
            for fragment in fragments
        }
        units: tuple[SourceUnit, ...] = tuple(
            sorted(visible.values(), key=lambda unit: self.positions[unit.id])
        )
        return source_unit_views(fragments, units)
