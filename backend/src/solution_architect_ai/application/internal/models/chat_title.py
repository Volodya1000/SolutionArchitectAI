import re
from dataclasses import dataclass
from typing import Annotated, ClassVar
from unicodedata import category

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.chat_title_models import TitleConversation


class ChatTitle(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", strict=True)
    title: Annotated[str, StringConstraints(min_length=1, max_length=80)]

    @field_validator("title")
    @classmethod
    def plain_title(cls, value: str) -> str:
        if value != value.strip() or any(category(char).startswith("C") for char in value):
            raise ValueError("Title must be one trimmed line")
        if re.search(r"[<>`*_\[\]{}|~]|https?://|^(?:#+|[-+>]|\d+[.)])\s|^[\"']|[\"']$", value):
            raise ValueError("Title must be plain text")
        return value


@dataclass(frozen=True)
class TitlePolicy:
    profile: ModelProfile
    request_seconds: float
    deadline_seconds: float


def title_context(conversation: TitleConversation) -> str:
    # No attachments, metadata, retrieval context, identifiers or hidden system messages.
    def bounded_text(text: str) -> str:
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[image omitted]", text)
        text = re.sub(r"data:[^\s)]+", "[attachment omitted]", text)
        return text[:1200]

    return (
        "User:\n"
        + bounded_text(conversation.user_text)
        + "\nAssistant:\n"
        + bounded_text(conversation.assistant_text)
    )
