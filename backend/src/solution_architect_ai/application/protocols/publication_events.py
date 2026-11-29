from typing import Protocol
from uuid import UUID


class PublicationObserver(Protocol):
    async def reached(self, point: str, operation_id: UUID) -> None: ...


class PublicationEvents:
    async def reached(self, point: str, operation_id: UUID) -> None:
        # Composition injects a controlled observer only for fault tests.
        del point, operation_id
