from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.protocols.outbound.architecture_repository_protocols import (
    ArchitectureDraftRepository,
    ArchitecturePublicationRepository,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureAnalysisStore,
    ArchitectureCatalogStore,
    CheckJournalStore,
)
from solution_architect_ai.application.protocols.outbound.publication_protocols import (
    PublicationStore,
)


class ArchitectureStore(
    ArchitectureCatalogStore,
    ArchitectureAnalysisStore,
    Protocol,
):
    """Complete adapter contract, used only at composition and implementation boundaries."""

    @property
    def checks(self) -> CheckJournalStore: ...

    @property
    def publication(self) -> PublicationStore: ...

    async def reserve_sources(self, operation_id: UUID, version_ids: tuple[UUID, ...]) -> None: ...
    async def finalize_source_pins(self, operation_id: UUID, commit_sha: str) -> None: ...


class RepositoryLock(Protocol):
    def acquire(self, repository_id: UUID) -> AbstractAsyncContextManager[None]: ...


class ArchitectureRepository(
    ArchitectureDraftRepository, ArchitecturePublicationRepository, Protocol
):
    """Complete adapter contract; consumers should prefer a capability protocol."""
