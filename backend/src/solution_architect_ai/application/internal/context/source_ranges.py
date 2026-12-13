import re
from itertools import pairwise


def source_range_bounds(text: str) -> list[tuple[int, int]]:
    boundaries: list[int] = [
        0,
        *(match.end() for match in re.finditer(r"[.!?]\s+(?=\S)", text)),
        len(text),
    ]
    return [
        (offset, min(offset + 8000, end))
        for start, end in pairwise(boundaries)
        for offset in range(start, end, 8000)
    ]


def source_range_alias(index: int, start: int, end: int, length: int) -> str:
    return f"f{index}" if start == 0 and end == length else f"f{index}:{start}:{end}"
