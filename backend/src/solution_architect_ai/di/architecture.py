from functools import partial

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.protocols.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.store_context_protocols import StoreContext
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class ArchitectureProvider(Provider):
    @provide(scope=Scope.APP)
    def architecture_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[ArchitectureStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
        )

    @provide(scope=Scope.APP)
    def architecture_codec(self) -> ArchitectureCodec:
        return JsonArchitectureCodec()

    @provide(scope=Scope.APP)
    def architecture_service(
        self,
        store_context: StoreContext[ArchitectureStore],
        codec: ArchitectureCodec,
        actor: ActorContext,
    ) -> ArchitectureService:
        return ArchitectureService(store_context, codec, actor)
