from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.outbound.analysis_models import (
    AnalysisSnapshotInput,
    RequirementInput,
    RuleInput,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    ModelFile,
    PublicationEvidence,
    PublishRefResult,
    Revision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.publication_protocols import (
    PublicationStore,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement


class ArchitectureCodec(Protocol):
    def decode(self, raw: str) -> DecodedModel: ...
    def encode(self, model: ArchitectureModel) -> str: ...


class ArchitectureStore(Protocol):
    publication: PublicationStore

    async def find_catalog_import(
        self, workspace_id: UUID, operation_id: UUID, digest: str
    ) -> DraftRevision | None: ...
    async def save_catalog_import(
        self, workspace_id: UUID, operation_id: UUID, digest: str, version: int
    ) -> None: ...
    async def accepted_proposals(self) -> tuple[ProposalRecord, ...]: ...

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
    async def revisions(self, task_id: UUID) -> tuple[DraftRevision, ...]: ...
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
    def hold_ref(
        self, scope: RepositoryScope, branch_ref: str, expected_sha: str
    ) -> AbstractAsyncContextManager[None]: ...
    async def read_revision(self, scope: RepositoryScope, sha: str) -> Revision: ...
    async def read_files(self, scope: RepositoryScope, sha: str) -> tuple[ModelFile, ...]: ...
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
    async def cleanup_staging(
        self,
        scope: RepositoryScope,
        frozen: FrozenCommit,
        branch_ref: str,
        evidence: PublicationEvidence,
    ) -> None: ...
