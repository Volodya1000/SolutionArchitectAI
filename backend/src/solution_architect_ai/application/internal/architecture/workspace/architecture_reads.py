from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.workspace.draft_mapping import (
    draft_view,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.task_models import TaskArchitectureStatus
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_repository_protocols import (
    ArchitectureRevisionReader,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureReadStore,
    DraftReader,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


async def read_draft(
    context: StoreContext[DraftReader],
    codec: ArchitectureCodec,
    task_id: UUID,
    version: int | None = None,
    *,
    last_valid: bool = False,
) -> DraftView:
    store: DraftReader
    async with context.open() as store:
        current: DraftRevision | None = await store.current(task_id)
        if current is None:
            raise Missing("architecture_draft")
        if last_valid:
            version = current.last_valid_version
            if version is None:
                raise Missing("last_valid_draft")
        revision: DraftRevision = (
            await store.revision(task_id, version) if version is not None else current
        )
        return draft_view(revision, codec)


async def read_architecture_status(
    context: ArchitectureTaskContext[ArchitectureReadStore], repository: ArchitectureRevisionReader
) -> TaskArchitectureStatus:
    store: ArchitectureReadStore
    async with context.store_context.open() as store:
        status: TaskArchitectureStatus = await store.publication.architecture_status(
            context.scope.workspace_id
        )
    return await observe_architecture_status(status, context.scope, repository)


async def observe_architecture_status(
    status: TaskArchitectureStatus, scope: RepositoryScope, repository: ArchitectureRevisionReader
) -> TaskArchitectureStatus:
    observed: str | None = None
    if status.binding.branch_ref is not None and status.binding.head_sha is not None:
        observed = await repository.read_head(scope, status.binding.branch_ref)
    return replace(status, observed_head=observed)


async def read_authorized_revision(
    context: ArchitectureTaskContext[ArchitectureReadStore],
    repository: ArchitectureRevisionReader,
    sha: str,
) -> Revision:
    store: ArchitectureReadStore
    async with context.store_context.open() as store:
        if not await store.publication.revision_accessible(context.binding, sha):
            raise Missing("architecture_revision")
    return await repository.read_revision(context.scope, sha)
