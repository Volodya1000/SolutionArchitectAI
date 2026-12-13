import re
from dataclasses import replace
from itertools import pairwise

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)


def source_selection_bindings(part: ContextPart) -> dict[str, ContextFragment]:
    """Offer exact, bounded source ranges; separators remain part of the original text."""
    bindings: dict[str, ContextFragment] = {}
    for index, fragment in enumerate(part.fragments):
        boundaries: list[int] = [
            0,
            *(match.end() for match in re.finditer(r"[.!?]\s+(?=\S)", fragment.text)),
            len(fragment.text),
        ]
        for start, end in pairwise(boundaries):
            for offset in range(start, end, 8000):
                stop: int = min(offset + 8000, end)
                alias: str = (
                    f"f{index}"
                    if offset == 0 and stop == len(fragment.text)
                    else f"f{index}:{offset}:{stop}"
                )
                bindings[alias] = replace(
                    fragment, text=fragment.text[offset:stop], offset=fragment.offset + offset
                )
    return bindings
