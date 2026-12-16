from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalIndexItem,
    ProposalProgress,
    ProposalReceipt,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.proposal_models import (
    ProposalRecord,
    ProposalTermination,
)
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    DocumentVersionReader,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureModelRegistry,
    CurrentAnalysisReader,
    DraftWriter,
)
from solution_architect_ai.application.protocols.outbound.publication_protocols import (
    PublicationStore,
)


class ProposalArchitectureStore(
    DraftWriter, ArchitectureModelRegistry, CurrentAnalysisReader, Protocol
):
    """Capabilities used inside the proposal acceptance transaction."""

    @property
    def publication(self) -> PublicationStore: ...


class ProposalStore(Protocol):
    @property
    def discussion_documents(self) -> DocumentVersionReader: ...

    @property
    def architecture(self) -> ProposalArchitectureStore: ...

    async def discussion_basis(
        self, chat_id: UUID, selection: DiscussionSelection, *, lock: bool = False
    ) -> DiscussionBasis: ...

    async def lock_commands(self) -> None: ...

    async def chat(self, chat_id: UUID, *, lock: bool = False) -> None: ...
    async def get(self, proposal_id: UUID, *, lock: bool = False) -> ProposalRecord: ...
    async def progress(self, proposal_id: UUID) -> ProposalProgress: ...
    async def replay(self, operation_id: UUID, digest: str) -> ProposalReceipt | None: ...
    async def replay_acceptance(self, operation_id: UUID, digest: str) -> ProposalView | None: ...
    async def replay_applicability(
        self, operation_id: UUID, digest: str
    ) -> ProposalView | None: ...
    async def save_applicability(
        self, record: ProposalRecord, operation_id: UUID, digest: str
    ) -> None: ...
    async def claim(self, record: ProposalRecord, digest: str) -> tuple[ProposalReceipt, bool]: ...
    async def finish(self, record: ProposalRecord) -> bool: ...
    async def fail(self, proposal_id: UUID, status: ProposalStatus, diagnostic: str) -> None: ...
    async def decision(
        self, view: ProposalView, operation_id: UUID, digest: str, action: ProposalAction
    ) -> None: ...
    async def index(self) -> tuple[ProposalIndexItem, ...]: ...
    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]: ...
    async def recover(
        self, termination: ProposalTermination, *, expired_before: datetime | None = None
    ) -> None: ...


class ProposalExecutor(Protocol):
    def submit(self, proposal_id: UUID, operation: Callable[[], Awaitable[None]]) -> None: ...
    def cancel(self, proposal_id: UUID) -> None: ...
    async def retry_persistence[T](self, operation: Callable[[], Awaitable[T]]) -> T: ...
