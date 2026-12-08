from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.outbound.chat_title_models import TitleConversation


class ChatTitleStore(Protocol):
    async def claim_title(self) -> TitleConversation | None: ...
    async def finish_title(self, chat_id: UUID, title: str | None) -> None: ...
