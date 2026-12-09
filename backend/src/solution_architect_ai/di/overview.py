from dishka import Provider, Scope, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.protocols.outbound.overview_protocols import OverviewReader
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.task_overview_service import TaskOverviewService
from solution_architect_ai.persistence.overview.reader import SqlAlchemyOverviewReader
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class OverviewProvider(Provider):
    scope: Scope = Scope.APP

    @provide
    def overview_reader_context(
        self, database_sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[OverviewReader]:
        return SqlAlchemyStoreContext(database_sessions, SqlAlchemyOverviewReader)

    service: CompositeDependencySource = provide(TaskOverviewService)
