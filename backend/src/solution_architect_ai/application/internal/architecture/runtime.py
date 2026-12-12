from dataclasses import dataclass

from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.protocols.outbound.publication_runner_protocols import (
    PublicationCommandRunner,
)


@dataclass(frozen=True)
class PublicationRuntime:
    repository: ArchitectureRepository
    lock: RepositoryLock
    sources: SourcePinService
    events: PublicationObserver
    runner: PublicationCommandRunner
