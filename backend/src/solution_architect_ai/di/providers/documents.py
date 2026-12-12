from functools import partial

from dishka import Provider, Scope, alias, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    DocumentContentReader,
    DocumentReader,
    DocumentVersionReader,
    ParsedDocumentReader,
    WorkspaceDocumentReader,
)
from solution_architect_ai.application.protocols.outbound.brd_addendum_protocols import (
    BrdAddendumStore,
)
from solution_architect_ai.application.protocols.outbound.document_protocols import (
    DocumentParser,
    DocumentStore,
    FileStorage,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.infrastructure.parsers.document_parser import (
    DocumentParser as FormatDocumentParser,
)
from solution_architect_ai.infrastructure.storage.local_files_storage import LocalFileStorage
from solution_architect_ai.persistence.documents.brd_addendum_store import (
    SqlAlchemyBrdAddendumStore,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class DocumentProvider(Provider):
    @provide(scope=Scope.APP)
    def document_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[DocumentStore]:
        return SqlAlchemyStoreContext(
            database_sessions,
            partial(SqlAlchemyDocumentStore, task_id=DEFAULT_TASK_ID),
        )

    @provide(scope=Scope.APP)
    def files_storage(self, settings: Settings) -> FileStorage:
        return LocalFileStorage(settings.storage.root)

    document_parser: CompositeDependencySource = provide(
        FormatDocumentParser, provides=DocumentParser, scope=Scope.APP
    )

    document_service: CompositeDependencySource = provide(DocumentService, scope=Scope.APP)
    parsed_document_reader: CompositeDependencySource = alias(
        DocumentService, provides=ParsedDocumentReader
    )
    document_version_reader: CompositeDependencySource = alias(
        DocumentService, provides=DocumentVersionReader
    )
    document_content_reader: CompositeDependencySource = alias(
        DocumentService, provides=DocumentContentReader
    )
    document_reader: CompositeDependencySource = alias(DocumentService, provides=DocumentReader)
    workspacedocument_reader: CompositeDependencySource = alias(
        DocumentService, provides=WorkspaceDocumentReader
    )

    @provide(scope=Scope.APP)
    def addendum_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[BrdAddendumStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlAlchemyBrdAddendumStore, task_id=actor.task_id)
        )

    addendum_service: CompositeDependencySource = provide(BrdAddendumService, scope=Scope.APP)
