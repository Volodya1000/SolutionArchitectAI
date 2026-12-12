from dataclasses import dataclass


def _integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class PositiveRevision:
    value: int

    def __post_init__(self) -> None:
        if not _integer(self.value) or self.value < 1:
            raise ValueError("Revision must be a positive integer")


@dataclass(frozen=True)
class FragmentCoverage:
    total: int
    processed: int
    complete: bool

    def __post_init__(self) -> None:
        if (
            not _integer(self.total)
            or not _integer(self.processed)
            or not 0 <= self.processed <= self.total
        ):
            raise ValueError("Coverage requires 0 <= processed_fragments <= total_fragments")
        # Equal counts do not prove semantic completeness (warnings/review may remain).
        if self.complete and self.processed != self.total:
            raise ValueError("Complete coverage requires every fragment to be processed")


@dataclass(frozen=True)
class SourceRange:
    start: int
    end: int

    def __post_init__(self) -> None:
        if not _integer(self.start) or not _integer(self.end) or not 1 <= self.start <= self.end:
            raise ValueError("Source range requires 1 <= start <= end")
