import asyncio
from uuid import UUID

from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)


class PublicationGate:
    def __init__(self, observer: PublicationObserver | None) -> None:
        self.observer: PublicationObserver | None = observer
        self.enabled: bool = False

    async def reached(self, point: str, operation_id: UUID) -> None:
        if self.enabled and self.observer is not None:
            await self.observer.reached(point, operation_id)


class PublicationBarrier:
    def __init__(self, point: str) -> None:
        self.point: str = point
        self.arrived: asyncio.Event = asyncio.Event()
        self.release: asyncio.Event = asyncio.Event()

    async def reached(self, point: str, operation_id: UUID) -> None:
        del operation_id
        if point == self.point:
            self.arrived.set()
            await self.release.wait()
