from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


async def read_authorized_revision(
    context: StoreContext[ArchitectureStore],
    binding: TaskBinding,
    repository: ArchitectureRepository,
    scope: RepositoryScope,
    sha: str,
) -> Revision:
    store: ArchitectureStore
    async with context.open() as store:
        if not await store.publication.revision_accessible(binding, sha):
            raise Missing("architecture_revision")
    return await repository.read_revision(scope, sha)
