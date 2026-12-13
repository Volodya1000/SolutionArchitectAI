"""A planning estimate, never an upper bound or proof of semantic completeness."""

from math import ceil
from uuid import UUID

from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.source_ranges import source_range_bounds
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.protocols.outbound.chat_protocols import TokenCounter
from solution_architect_ai.domain.messages import MessageRole


def estimate_response_tokens(
    fragments: tuple[ContextFragment, ...], tokens: TokenCounter, expansion: float = 2.0
) -> int:
    # Source volume is independent of parser fragmentation. Expansion covers wording,
    # normalization, evidence and JSON. Calibrate against observed usage on a fixed
    # corpus; dense specifications can exceed this estimate.
    source: MessageView = MessageView(
        id=UUID(int=0),
        role=MessageRole.USER,
        content="\n".join(item.text for item in fragments),
        position=0,
        incomplete=False,
    )
    empty: MessageView = MessageView(
        id=UUID(int=0), role=MessageRole.USER, content="", position=0, incomplete=False
    )
    return 32 + ceil(max(0, tokens.count([source]) - tokens.count([empty])) * expansion)


def estimate_inventory_tokens(fragments: tuple[ContextFragment, ...], expansion: float) -> int:
    # Selectors encode category and range IDs, not source prose. At expansion 2,
    # allow 48 tokens/range (observed mean 29, peak 35.32 across 25 P04 requests).
    ranges: int = sum(len(source_range_bounds(item.text)) for item in fragments)
    return 64 + ceil(24 * ranges * expansion)
