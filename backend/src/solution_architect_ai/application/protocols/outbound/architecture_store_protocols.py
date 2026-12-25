from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.check_models import CheckRecord
from solution_architect_ai.application.models.outbound.analysis_models import (
    AnalysisSnapshotInput,
    RequirementInput,
    RuleInput,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.publication_protocols import (
    PublicationReader,
    PublicationStore,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement


class DraftReader(Protocol):
    async def current(self, task_id: UUID, *, lock: bool = False) -> DraftRevision | None: ...
    async def revision(self, task_id: UUID, version: int) -> DraftRevision: ...


class CheckStore(DraftReader, Protocol):
    async def analysis_revision(self, task_id: UUID, run_id: UUID, cycle: int) -> DraftRevision: ...
    @property
    def checks(self) -> "CheckJournalStore": ...


class CheckJournalStore(Protocol):
    async def latest_versions(self, document_ids: frozenset[UUID]) -> frozenset[UUID]: ...
    async def find_check(self, operation_id: UUID) -> CheckRecord | None: ...
    async def check_history(self) -> tuple[CheckRecord, ...]: ...
    async def save_check(self, record: CheckRecord) -> None: ...


class DraftWriter(DraftReader, Protocol):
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


class ArchitectureModelRegistry(Protocol):
    async def register_model_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...
    async def validate_registered_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...


class ArchitectureRevisionRegistry(Protocol):
    async def register_model_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...
    async def validate_registered_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...

    async def register_requirement_revision(
        self, workspace_id: UUID, requirement: RequirementInput
    ) -> Requirement: ...
    async def register_rule_revision(
        self, workspace_id: UUID, rule: RuleInput
    ) -> ArchitectureRule: ...


class ArchitectureCatalogReader(DraftReader, Protocol):
    async def accepted_proposals(self) -> tuple[ProposalRecord, ...]: ...


class ArchitectureCatalogStore(DraftWriter, ArchitectureRevisionRegistry, Protocol):
    async def analysis_revision(self, task_id: UUID, run_id: UUID, cycle: int) -> DraftRevision: ...

    async def find_catalog_import(
        self, workspace_id: UUID, operation_id: UUID, digest: str
    ) -> DraftRevision | None: ...
    async def save_catalog_import(
        self, workspace_id: UUID, operation_id: UUID, digest: str, version: int
    ) -> None: ...

    async def accepted_proposals(self) -> tuple[ProposalRecord, ...]: ...


class ArchitectureAnalysisStore(DraftWriter, ArchitectureRevisionRegistry, Protocol):
    @property
    def publication(self) -> PublicationReader: ...

    async def analysis_input(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis, *, latest: bool = False
    ) -> AnalysisSnapshotInput: ...
    async def find_analysis_import(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis
    ) -> DraftRevision | None: ...
    async def analysis_revision(self, task_id: UUID, run_id: UUID, cycle: int) -> DraftRevision: ...
    async def append_analysis_snapshot(
        self,
        task_id: UUID,
        workspace_id: UUID,
        command: ImportAnalysis,
        selected: AnalysisSnapshotInput,
        model: ArchitectureModel,
        codec: ArchitectureCodec,
    ) -> DraftRevision: ...


class ArchitectureSourcePins(Protocol):
    async def reserve_sources(self, operation_id: UUID, version_ids: tuple[UUID, ...]) -> None: ...
    async def finalize_source_pins(self, operation_id: UUID, commit_sha: str) -> None: ...


class ArchitectureReadStore(DraftReader, Protocol):
    @property
    def publication(self) -> PublicationReader: ...


class ArchitecturePublicationStore(
    ArchitectureCatalogReader,
    DraftWriter,
    ArchitectureSourcePins,
    ArchitectureModelRegistry,
    Protocol,
):
    """One transactional adapter for publication, draft rebasing and source reservations."""

    @property
    def publication(self) -> PublicationStore: ...


class CurrentAnalysisReader(Protocol):
    async def analysis_input(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis, *, latest: bool = False
    ) -> AnalysisSnapshotInput: ...


class ArchitectureProposalReader(ArchitectureReadStore, CurrentAnalysisReader, Protocol):
    async def analysis_revision(self, task_id: UUID, run_id: UUID, cycle: int) -> DraftRevision: ...

    async def validate_registered_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]: ...
