from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class TitleConversation:
    chat_id: UUID
    user_text: str
    assistant_text: str
