from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from solution_architect_ai.application.models.analysis_models import (
    AnalysisSnapshotInput,
    ImportAnalysis,
    RequirementInput,
    RuleInput,
)
from solution_architect_ai.application.models.git_models import (
    CommitMetadata,
    FrozenCommit,
    ModelDiff,
    PublicationEvidence,
    PublishRefResult,
    Revision,
)
from solution_architect_ai.application.models.task_models import (
    CreateTask,
    RepositoryScope,
    TaskBinding,
)
from solution_architect_ai.application.protocols.publication_protocols import PublicationStore
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement

if TYPE_CHECKING:
    from solution_architect_ai.application.services.architecture_analysis_service import (
        ArchitectureAnalysisService,
    )
    from solution_architect_ai.application.services.architecture_history_service import (
        ArchitectureHistoryService,
    )
    from solution_architect_ai.application.services.architecture_publication_service import (
        ArchitecturePublicationService,
    )
    from solution_architect_ai.application.services.architecture_service import ArchitectureService
    from solution_architect_ai.application.services.draft_base_service import DraftBaseService


class TaskArchitectureFactory(Protocol):
    async def for_task(self, task_id: UUID, *, write: bool = False) -> "ArchitectureService": ...


class TaskArchitecturePublicationFactory(Protocol):
    async def create_task(self, project_id: UUID, command: CreateTask) -> TaskBinding: ...
    async def publication_for_task(self, task_id: UUID) -> "ArchitecturePublicationService": ...
    async def history_for_task(self, task_id: UUID) -> "ArchitectureHistoryService": ...
    async def base_for_task(self, task_id: UUID) -> "DraftBaseService": ...


class TaskArchitectureAnalysisFactory(Protocol):
    async def analysis_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> "ArchitectureAnalysisService": ...


@dataclass(frozen=True)
class DecodedModel:
    model: ArchitectureModel | None
    validation: ValidationResult


@dataclass(frozen=True)
class DraftRevision:
    task_id: UUID
    version: int
    last_valid_version: int | None
    raw_json: str
    canonical_json: str | None
    validation: ValidationResult
    author_id: UUID
    author_name: str
    created_at: datetime
    base_head: str | None = None


class ArchitectureCodec(Protocol):
    def decode(self, raw: str) -> DecodedModel: ...
    def encode(self, model: ArchitectureModel) -> str: ...


class ArchitectureStore(Protocol):
    publication: PublicationStore

    async def register_model_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...
    async def validate_registered_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...
    async def analysis_input(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis
    ) -> AnalysisSnapshotInput: ...
    async def find_analysis_import(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis
    ) -> DraftRevision | None: ...
    async def analysis_revision(self, task_id: UUID, run_id: UUID, cycle: int) -> DraftRevision: ...
    async def register_requirement_revision(
        self, workspace_id: UUID, requirement: RequirementInput
    ) -> Requirement: ...
    async def register_rule_revision(
        self, workspace_id: UUID, rule: RuleInput
    ) -> ArchitectureRule: ...
    async def append_analysis_snapshot(
        self,
        task_id: UUID,
        workspace_id: UUID,
        command: ImportAnalysis,
        selected: AnalysisSnapshotInput,
        model: ArchitectureModel,
        codec: ArchitectureCodec,
    ) -> DraftRevision: ...
    async def reserve_sources(self, operation_id: UUID, version_ids: tuple[UUID, ...]) -> None: ...
    async def finalize_source_pins(self, operation_id: UUID, commit_sha: str) -> None: ...
    async def current(self, task_id: UUID, *, lock: bool = False) -> DraftRevision | None: ...
    async def revision(self, task_id: UUID, version: int) -> DraftRevision: ...
    async def append(
        self,
        task_id: UUID,
        expected_version: int,
        raw_json: str,
        canonical_json: str | None,
        *,
        validation: ValidationResult,
        base_head: str | None = None,
    ) -> DraftRevision: ...


class RepositoryLock(Protocol):
    def acquire(self, repository_id: UUID) -> AbstractAsyncContextManager[None]: ...


class ArchitectureRepository(Protocol):
    async def diff_model(
        self, scope: RepositoryScope, from_sha: str, model: ArchitectureModel
    ) -> ModelDiff: ...
    async def write_objects(self, scope: RepositoryScope, frozen: FrozenCommit) -> None: ...
    async def stage_commit(self, scope: RepositoryScope, frozen: FrozenCommit) -> str: ...
    async def provision(self, scope: RepositoryScope, model: ArchitectureModel) -> str: ...
    async def read_head(self, scope: RepositoryScope, branch_ref: str) -> str: ...
    async def read_revision(self, scope: RepositoryScope, sha: str) -> Revision: ...
    async def create_task_branch(
        self, scope: RepositoryScope, branch_ref: str, base_main_sha: str, operation_id: UUID
    ) -> str: ...
    def plan_commit(
        self, scope: RepositoryScope, model: ArchitectureModel, metadata: CommitMetadata
    ) -> FrozenCommit: ...
    async def commit_changes(self, scope: RepositoryScope, frozen: FrozenCommit) -> str: ...
    async def publish_ref(
        self, scope: RepositoryScope, branch_ref: str, expected_head: str, result_sha: str
    ) -> PublishRefResult: ...
    async def diff(self, scope: RepositoryScope, from_sha: str, to_sha: str) -> ModelDiff: ...
    async def inspect_operation(
        self, scope: RepositoryScope, branch_ref: str, frozen: FrozenCommit
    ) -> PublicationEvidence: ...
    async def cleanup_staging(self, scope: RepositoryScope, frozen: FrozenCommit) -> None: ...
