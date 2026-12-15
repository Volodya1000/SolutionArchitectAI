from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.messages.utils import count_tokens_approximately
from tiktoken import Encoding, get_encoding

from solution_architect_ai.application.internal.prompts.chat_prompts import render_chat
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.infrastructure.prompts import build_messages


class LangChainTokenCounter:
    def __init__(
        self, chars_per_token: float, *, chat_prompt: bool = True, encoding_name: str | None = None
    ) -> None:
        self.chars_per_token: float = chars_per_token
        self.chat_prompt: bool = chat_prompt
        self.encoding: Encoding | None = get_encoding(encoding_name) if encoding_name else None

    @property
    def accuracy(self) -> str:
        return "text_exact_framing_estimated" if self.encoding else "approximate"

    def count(self, messages: list[MessageView]) -> int:
        inputs: list[BaseMessage] = [
            *build_messages(render_chat(messages) if self.chat_prompt else messages),
            AIMessage(content=""),
        ]
        if self.encoding is not None:
            # The configured encoding counts text exactly. Provider-specific framing,
            # reasoning tokens and native-schema compilation still need a service reserve.
            return sum(
                len(self.encoding.encode(item.text, disallowed_special=())) + 4 for item in inputs
            )
        return count_tokens_approximately(inputs, chars_per_token=self.chars_per_token)
