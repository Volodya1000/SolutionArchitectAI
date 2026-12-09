from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import (
    ChangeDiscussionState,
    ChatCreate,
    ChatSnapshot,
    ChatUpdate,
    ChatView,
    DiscussionStateView,
    ModelStatus,
    Preferences,
    RunView,
    StartRun,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import (
    LLM,
    ChatStore,
    ResourceProbe,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.runs import RunStatus


class ChatService:
    def __init__(
        self,
        chat_store_context: StoreContext[ChatStore],
        model: str,
        config_digest: str,
        resource_probe: ResourceProbe,
        llm: LLM,
    ) -> None:
        self.chat_store_context: StoreContext[ChatStore] = chat_store_context
        self.model: str = model
        self.config_digest: str = config_digest
        self.resource_probe: ResourceProbe = resource_probe
        self.llm: LLM = llm

    async def model_status(self) -> ModelStatus:
        return await self.llm.status()

    async def list_chats(self) -> list[ChatView]:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.queries.list_chats()

    async def create_chat(self, command: ChatCreate) -> ChatView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.create_chat(command.title)

    async def update_chat(self, chat_id: UUID, command: ChatUpdate) -> ChatView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.update_chat(chat_id, command)

    async def chat(self, chat_id: UUID) -> ChatView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.queries.get_chat(chat_id)

    async def change_discussion_state(
        self, chat_id: UUID, command: ChangeDiscussionState
    ) -> DiscussionStateView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.change_discussion_state(chat_id, command)

    async def snapshot(self, chat_id: UUID) -> ChatSnapshot:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.queries.snapshot(chat_id)

    async def preferences(self) -> Preferences:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.queries.preferences()

    async def save_preferences(self, command: Preferences) -> Preferences:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.update_preferences(command)

    async def start(self, chat_id: UUID, command: StartRun) -> RunView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.start(chat_id, command, self.model, self.config_digest)

    async def run(self, run_id: UUID) -> RunView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.queries.get_run(run_id)

    async def cancel(self, run_id: UUID) -> RunView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.set_status(run_id, RunStatus.CANCELLING)

    async def ready(self) -> None:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            await store.queries.ready()
        await self.resource_probe.check()
