import asyncio

from solution_architect_ai.application.internal.workflows.architecture_recovery import (
    ArchitectureRecovery,
)


class ArchitectureRecoveryWorker:
    def __init__(self, recovery: ArchitectureRecovery) -> None:
        self.recovery: ArchitectureRecovery = recovery
        self.stopping: asyncio.Event = asyncio.Event()

    async def recover(self) -> None:
        await self.recovery.recover_pending()

    async def serve(self) -> None:
        while not self.stopping.is_set():
            try:
                await asyncio.wait_for(self.stopping.wait(), 5)
            except TimeoutError:
                await self.recover()
