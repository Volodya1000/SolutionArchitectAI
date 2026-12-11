from collections.abc import Callable, Iterator
from itertools import groupby
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.context.context_errors import ContextTooLarge
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ExtractionWindow,
    SourceSelection,
    SourceUnit,
)
from solution_architect_ai.application.internal.context.extraction.source_units import (
    source_identity,
)

type FitsSources = Callable[[tuple[ContextFragment, ...], frozenset[str]], bool]
type SplitSource = Callable[[ContextFragment], list[ContextFragment]]


def select_sources(
    sources: tuple[ContextFragment, ...],
    excluded: frozenset[str],
    requested: SourceSelection | None,
) -> SourceSelection:
    identities: dict[str, tuple[str, str, str]] = {
        str(fragment.fragment_id): source_identity(fragment) for fragment in sources
    }
    if len(identities) != len(sources):
        raise Conflict("source_selection_ambiguous")
    available: frozenset[str] = frozenset(identities) - excluded
    selection: SourceSelection = requested or SourceSelection(available)
    if (
        not selection.primary_fragment_ids
        or selection.primary_fragment_ids & selection.context_fragment_ids
        or not (selection.primary_fragment_ids | selection.context_fragment_ids) <= available
    ):
        raise Conflict("source_selection_changed")
    primary_scopes: set[tuple[str, str, str]] = {
        identities[identifier] for identifier in selection.primary_fragment_ids
    }
    if any(
        identities[identifier] not in primary_scopes
        for identifier in selection.context_fragment_ids
    ):
        raise Conflict("source_selection_changed")
    return selection


class SourceUnitPacker:
    def __init__(
        self,
        units: tuple[SourceUnit, ...],
        selection: SourceSelection,
        fits_sources: FitsSources,
        split_source: SplitSource,
    ) -> None:
        self.selection: SourceSelection = selection
        self.fits_sources: FitsSources = fits_sources
        self.split_source: SplitSource = split_source
        self.allowed: frozenset[str] = (
            selection.primary_fragment_ids | selection.context_fragment_ids
        )
        self.units: tuple[SourceUnit, ...] = tuple(
            unit
            for unit in units
            if any(str(fragment.fragment_id) in self.allowed for fragment in unit.fragments)
        )
        self.unit_indices: dict[UUID, int] = {
            fragment.fragment_id: index
            for index, unit in enumerate(self.units)
            for fragment in unit.fragments
        }
        self.positions: dict[UUID, int] = {
            fragment.fragment_id: index
            for index, fragment in enumerate(
                fragment for unit in self.units for fragment in unit.fragments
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
            if (primary == unit.fragments and not unit.oversized) or self.fits_sources(
                primary, self.identifiers(primary)
            ):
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
        _identity: tuple[str, str, str]
        grouped: Iterator[tuple[ContextFragment, ...]]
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
        available: int = len(atoms) - offset
        best: int = 1
        high: int = min(2, available)
        while self.group_fits(atoms[offset : offset + high]):
            best = high
            if high == available:
                return best
            high = min(high * 2, available)
        low: int = best + 1
        high -= 1
        while low <= high:
            middle: int = (low + high) // 2
            if self.group_fits(atoms[offset : offset + middle]):
                best, low = middle, middle + 1
            else:
                high = middle - 1
        return best

    def group_fits(self, atoms: list[tuple[ContextFragment, ...]]) -> bool:
        primary: tuple[ContextFragment, ...] = self.flatten(atoms)
        identifiers: frozenset[str] = self.identifiers(primary)
        # Separate slices of one raw fragment cannot become interchangeable f aliases.
        return len(identifiers) == len(primary) and self.fits_sources(primary, identifiers)
