from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    ModelFile,
    PublicationEvidence,
    PublishRefResult,
    Revision,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ArchitectureRevisionReader(Protocol):
    async def read_head(self, scope: RepositoryScope, branch_ref: str) -> str: ...
    async def read_revision(self, scope: RepositoryScope, sha: str) -> Revision: ...
    async def read_files(self, scope: RepositoryScope, sha: str) -> tuple[ModelFile, ...]: ...
    async def diff(self, scope: RepositoryScope, from_sha: str, to_sha: str) -> ModelDiff: ...


class ArchitectureDraftRepository(ArchitectureRevisionReader, Protocol):
    async def diff_model(
        self, scope: RepositoryScope, from_sha: str, model: ArchitectureModel
    ) -> ModelDiff: ...
    def hold_ref(
        self, scope: RepositoryScope, branch_ref: str, expected_sha: str
    ) -> AbstractAsyncContextManager[None]: ...


class ArchitectureCommitPlanner(Protocol):
    def plan_commit(
        self, scope: RepositoryScope, model: ArchitectureModel, metadata: CommitMetadata
    ) -> FrozenCommit: ...


class ArchitecturePublicationRepository(
    ArchitectureRevisionReader, ArchitectureCommitPlanner, Protocol
):
    async def write_objects(self, scope: RepositoryScope, frozen: FrozenCommit) -> None: ...
    async def stage_commit(self, scope: RepositoryScope, frozen: FrozenCommit) -> str: ...
    async def provision(self, scope: RepositoryScope, model: ArchitectureModel) -> str: ...
    async def create_task_branch(
        self, scope: RepositoryScope, branch_ref: str, base_main_sha: str, operation_id: UUID
    ) -> str: ...
    async def commit_changes(self, scope: RepositoryScope, frozen: FrozenCommit) -> str: ...
    async def publish_ref(
        self, scope: RepositoryScope, branch_ref: str, expected_head: str, result_sha: str
    ) -> PublishRefResult: ...
    async def inspect_operation(
        self, scope: RepositoryScope, branch_ref: str, frozen: FrozenCommit
    ) -> PublicationEvidence: ...
    async def cleanup_staging(
        self,
        scope: RepositoryScope,
        frozen: FrozenCommit,
        branch_ref: str,
        evidence: PublicationEvidence,
    ) -> None: ...
