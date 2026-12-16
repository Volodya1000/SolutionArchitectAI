from solution_architect_ai.application.models.outbound.structured_models import StructuredMessage
from solution_architect_ai.domain.messages import MessageRole


def merge_system_messages(
    messages: tuple[StructuredMessage, ...],
) -> tuple[StructuredMessage, ...]:
    # Some compatible endpoints retain only one system message. Keep the schema,
    # language guidance and agent instructions together without promoting user data.
    merged: list[StructuredMessage] = []
    message: StructuredMessage
    for message in messages:
        if merged and message.role == merged[-1].role == MessageRole.SYSTEM:
            merged[-1] = StructuredMessage(
                MessageRole.SYSTEM, merged[-1].content + "\n\n" + message.content
            )
        else:
            merged.append(message)
    return tuple(merged)
