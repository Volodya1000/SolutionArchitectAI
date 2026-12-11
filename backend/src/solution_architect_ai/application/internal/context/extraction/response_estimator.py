"""A planning estimate, never an upper bound or proof of semantic completeness."""

from math import ceil
from uuid import UUID

from solution_architect_ai.application.internal.context.context_models import ContextFragment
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
