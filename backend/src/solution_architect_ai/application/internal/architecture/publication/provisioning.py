from solution_architect_ai.application.internal.architecture.runtime import PublicationRuntime
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


async def provision_repository(
    context: StoreContext[ArchitecturePublicationStore],
    runtime: PublicationRuntime,
    scope: RepositoryScope,
    seed: ArchitectureModel | None = None,
) -> str:
    # Match the file-lock -> SQL order used by task creation and publication.
    async with runtime.lock.acquire(scope.repository_id):
        store: ArchitecturePublicationStore
        async with context.open() as store:
            ready: bool = await store.publication.repository_is_ready(scope.workspace_id)
        head: str = (
            await runtime.repository.read_head(scope, "refs/heads/main")
            if ready
            else await runtime.repository.provision(
                scope, seed or ArchitectureModel(scope.workspace_id, "Workspace architecture")
            )
        )
        await runtime.repository.read_revision(scope, head)
        async with context.open() as store:
            await store.publication.mark_repository_ready(scope.workspace_id)
        return head
