from collections.abc import Callable
from itertools import groupby
from uuid import UUID

from solution_architect_ai.application.internal.context.context_errors import ContextTooLarge
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ExtractionWindow,
    SourceSelection,
    SourceUnit,
)
from solution_architect_ai.application.internal.context.source_units import source_identity

type FitsSources = Callable[[tuple[ContextFragment, ...], frozenset[str]], bool]
type SplitSource = Callable[[ContextFragment], list[ContextFragment]]


class SourceUnitPacker:
    def __init__(
        self,
        units: tuple[SourceUnit, ...],
        selection: SourceSelection,
        fits_sources: FitsSources,
        split_source: SplitSource,
    ) -> None:
        self.units: tuple[SourceUnit, ...] = units
        self.selection: SourceSelection = selection
        self.fits_sources: FitsSources = fits_sources
        self.split_source: SplitSource = split_source
        self.allowed: frozenset[str] = (
            selection.primary_fragment_ids | selection.context_fragment_ids
        )
        self.unit_indices: dict[UUID, int] = {
            fragment.fragment_id: index
            for index, unit in enumerate(units)
            for fragment in unit.fragments
        }
        self.positions: dict[UUID, int] = {
            fragment.fragment_id: index
            for index, fragment in enumerate(
                fragment for unit in units for fragment in unit.fragments
            )
        }

    def atoms(self) -> list[tuple[ContextFragment, ...]]:
        atoms: list[tuple[ContextFragment, ...]] = []
        unit: SourceUnit
        for unit in self.units:
            primary: tuple[ContextFragment, ...] = tuple(
                fragment
                for fragment in unit.fragments
                if str(fragment.fragment_id) in self.selection.primary_fragment_ids
            )
            if not primary:
                continue
            if self.fits_sources(primary, self.identifiers(primary)):
                atoms.append(primary)
            else:
                atoms.extend(
                    (piece,) for fragment in primary for piece in self.split_source(fragment)
                )
        return atoms

    @staticmethod
    def identifiers(fragments: tuple[ContextFragment, ...]) -> frozenset[str]:
        return frozenset(str(fragment.fragment_id) for fragment in fragments)

    @staticmethod
    def flatten(atoms: list[tuple[ContextFragment, ...]]) -> tuple[ContextFragment, ...]:
        return tuple(fragment for atom in atoms for fragment in atom)

    def ordered(self, fragments: tuple[ContextFragment, ...]) -> tuple[ContextFragment, ...]:
        return tuple(
            sorted(set(fragments), key=lambda item: (self.positions[item.fragment_id], item.offset))
        )

    def allowed_members(self, unit: SourceUnit) -> tuple[ContextFragment, ...]:
        return tuple(
            fragment for fragment in unit.fragments if str(fragment.fragment_id) in self.allowed
        )

    def anchors(self, primary: tuple[ContextFragment, ...]) -> tuple[ContextFragment, ...]:
        identifiers: frozenset[str] = self.identifiers(primary)
        result: list[ContextFragment] = []
        index: int
        for index in sorted({self.unit_indices[fragment.fragment_id] for fragment in primary}):
            unit: SourceUnit = self.units[index]
            result.extend(
                fragment
                for fragment in self.allowed_members(unit)
                if str(fragment.fragment_id) in self.selection.context_fragment_ids
            )
            if unit.oversized:
                anchor: ContextFragment = unit.fragments[0]
                if (
                    str(anchor.fragment_id) in self.allowed
                    and str(anchor.fragment_id) not in identifiers
                ):
                    result.append(anchor)
        return tuple(result)

    def neighbors(self, primary: tuple[ContextFragment, ...]) -> tuple[ContextFragment, ...]:
        indices: list[int] = sorted(
            {self.unit_indices[fragment.fragment_id] for fragment in primary}
        )
        identity: tuple[str, str, str] = source_identity(primary[0])
        return tuple(
            fragment
            for index in (indices[0] - 1, indices[-1] + 1)
            if 0 <= index < len(self.units)
            for fragment in self.allowed_members(self.units[index])
            if source_identity(fragment) == identity
        )

    def window(
        self,
        atoms: list[tuple[ContextFragment, ...]],
        offset: int,
        maximum: int,
    ) -> tuple[ExtractionWindow, int]:
        use_neighbors: bool
        for use_neighbors in (True, False):
            count: int
            for count in range(maximum, 0, -1):
                primary: tuple[ContextFragment, ...] = self.flatten(atoms[offset : offset + count])
                extra: tuple[ContextFragment, ...] = self.anchors(primary)
                if use_neighbors:
                    extra = (*extra, *self.neighbors(primary))
                visible: tuple[ContextFragment, ...] = self.ordered((*primary, *extra))
                if self.fits_sources(visible, self.identifiers(primary)):
                    return ExtractionWindow(visible, primary), count
        primary = self.flatten(atoms[offset : offset + maximum])
        if not self.fits_sources(primary, self.identifiers(primary)):
            raise ContextTooLarge("source_unit_metadata_exceeds_context")
        return ExtractionWindow(primary, primary), maximum

    def pack(self) -> list[ExtractionWindow]:
        result: list[ExtractionWindow] = []
        for _identity, grouped in groupby(self.atoms(), key=lambda atom: source_identity(atom[0])):
            atoms: list[tuple[ContextFragment, ...]] = list(grouped)
            offset: int = 0
            while offset < len(atoms):
                count: int = self.group_length(atoms, offset)
                window: ExtractionWindow
                used: int
                window, used = self.window(atoms, offset, count)
                result.append(window)
                offset += used
        visible: frozenset[str] = frozenset(
            str(fragment.fragment_id) for window in result for fragment in window.fragments
        )
        if not self.selection.context_fragment_ids <= visible:
            raise ContextTooLarge("selected_context_not_representable")
        return result

    def group_length(self, atoms: list[tuple[ContextFragment, ...]], offset: int) -> int:
        count: int = 1
        while offset + count < len(atoms):
            primary: tuple[ContextFragment, ...] = self.flatten(atoms[offset : offset + count + 1])
            if not self.fits_sources(primary, self.identifiers(primary)):
                break
            count += 1
        return count
