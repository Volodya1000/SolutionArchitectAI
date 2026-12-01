from functools import partial

from dishka import Provider, Scope, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.discussion_context_builder import (
    DiscussionContextBuilder,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
    DiscussionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.persistence.discussions.store import SqlAlchemyDiscussionStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class DiscussionProvider(Provider):
    @provide(scope=Scope.APP, override=True)
    def optional_discussion_context(
        self, discussion_context: DiscussionContext
    ) -> DiscussionContext | None:
        return discussion_context

    @provide(scope=Scope.APP)
    def discussion_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[DiscussionStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlAlchemyDiscussionStore, actor=actor)
        )

    discussion_service: CompositeDependencySource = provide(DiscussionService, scope=Scope.APP)

    discussion_context: CompositeDependencySource = provide(
        DiscussionContextBuilder, provides=DiscussionContext, scope=Scope.APP
    )
