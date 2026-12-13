from dataclasses import replace

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_ranges import (
    source_range_alias,
    source_range_bounds,
)


def source_selection_bindings(part: ContextPart) -> dict[str, ContextFragment]:
    """Offer exact, bounded source ranges; separators remain part of the original text."""
    bindings: dict[str, ContextFragment] = {}
    for index, fragment in enumerate(part.fragments):
        for start, end in source_range_bounds(fragment.text):
            alias: str = source_range_alias(index, start, end, len(fragment.text))
            bindings[alias] = replace(
                fragment, text=fragment.text[start:end], offset=fragment.offset + start
            )
    return bindings
