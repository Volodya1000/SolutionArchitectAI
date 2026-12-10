from collections.abc import Mapping
from dataclasses import dataclass

from solution_architect_ai.application.models.inbound.chat_dto import MessageView


@dataclass(frozen=True)
class PreparedDiscussion:
    messages: list[MessageView]
    references: Mapping[str, str]
    optional_memory: bool = False

    def model_history(self, history: list[MessageView]) -> list[MessageView]:
        result: list[MessageView] = []
        message: MessageView
        for message in history:
            content: str = message.content
            label: str
            target: str
            for label, target in sorted(self.references.items(), key=lambda item: -len(item[1])):
                content = content.replace(target, f"ref:{label}")
            result.append(message.model_copy(update={"content": content}))
        return result
