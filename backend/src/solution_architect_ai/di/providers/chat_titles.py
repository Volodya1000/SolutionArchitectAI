from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.models.chat_title import TitlePolicy
from solution_architect_ai.application.internal.workflows.chat.chat_title import ChatTitleWorkflow
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.chat_title_protocols import ChatTitleStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.infrastructure.workers.chat_title_worker import ChatTitleWorker
from solution_architect_ai.persistence.chat_title_store import SqlAlchemyChatTitleStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ChatTitleProvider(Provider):
    @provide(scope=Scope.APP)
    def title_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[ChatTitleStore]:
        return SqlAlchemyStoreContext[ChatTitleStore](database_sessions, SqlAlchemyChatTitleStore)

    @provide(scope=Scope.APP)
    def title_workflow(
        self,
        store_context: StoreContext[ChatTitleStore],
        generator: StructuredOutputGenerator,
        settings: Settings,
        capacity: CapacityGate,
    ) -> ChatTitleWorkflow:
        return ChatTitleWorkflow(
            store_context,
            generator,
            TitlePolicy(
                ModelProfile(
                    settings.llm.model,
                    StructuredMode(settings.llm.structured_mode),
                    settings.llm.context_window,
                    min(256, settings.llm.output_limit),
                    settings.llm.service_tokens,
                ),
                min(10, settings.llm.retry.request_timeout_seconds),
                min(15, settings.llm.retry.deadline_seconds),
            ),
            capacity,
        )

    @provide(scope=Scope.APP)
    def title_worker(self, workflow: ChatTitleWorkflow) -> ChatTitleWorker:
        return ChatTitleWorker(workflow)
