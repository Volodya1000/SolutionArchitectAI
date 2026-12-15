from collections.abc import Iterable
from typing import assert_never

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.messages import MessageRole


def build_messages(messages: Iterable[MessageView | StructuredMessage]) -> list[BaseMessage]:
    """Translate rendered messages without interpreting templates or adding instructions."""
    result: list[BaseMessage] = []
    for item in messages:
        match item.role:
            case MessageRole.SYSTEM:
                result.append(SystemMessage(content=item.content))
            case MessageRole.USER:
                result.append(HumanMessage(content=item.content))
            case MessageRole.ASSISTANT:
                result.append(AIMessage(content=item.content))
            case _:
                assert_never(item.role)
    return result
