import asyncio
import logging

from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.errors.transaction_errors import TransactionRetriesExhausted
from solution_architect_ai.application.internal.workflows.chat.chat_title import ChatTitleWorkflow

logger: logging.Logger = logging.getLogger(__name__)


class ChatTitleWorker:
    def __init__(self, workflow: ChatTitleWorkflow) -> None:
        self.workflow: ChatTitleWorkflow = workflow
        self.stopping: asyncio.Event = asyncio.Event()

    async def execute(self) -> None:
        try:
            await self.workflow.execute_one()
        except (StorageUnavailable, TransactionRetriesExhausted):
            logger.warning("chat_title_storage_unavailable")

    async def serve(self) -> None:
        group: asyncio.TaskGroup
        async with asyncio.TaskGroup() as group:
            active: asyncio.Task[None] | None = None
            while not self.stopping.is_set():
                if active is None or active.done():
                    if active is not None:
                        active.result()
                    active = group.create_task(self.execute())
                await self.wait_for_poll()
            if active is not None:
                active.cancel()

    async def wait_for_poll(self) -> None:
        try:
            await asyncio.wait_for(self.stopping.wait(), timeout=0.25)
        except TimeoutError:
            return
