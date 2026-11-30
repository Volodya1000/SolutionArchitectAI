from typing import Protocol
from uuid import UUID


class PublicationObserver(Protocol):
    async def reached(self, point: str, operation_id: UUID) -> None: ...
