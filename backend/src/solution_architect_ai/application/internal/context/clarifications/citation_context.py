from dataclasses import replace

from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    source_pins_match,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


def cited_fragment_span(fragment: ContextFragment, sources: list[SourceRef]) -> ContextFragment:
    quotes: list[str] = [source.quote for source in sources if source_pins_match(source, fragment)]
    if not quotes or any(not quote.strip() or quote not in fragment.text for quote in quotes):
        return fragment
    start: int = min(fragment.text.index(quote) for quote in quotes)
    end: int = max(fragment.text.index(quote) + len(quote) for quote in quotes)
    return replace(fragment, text=fragment.text[start:end], offset=fragment.offset + start)
