"""Load and pin the current verified draft without publishing or saving it."""

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.architecture_reads import (
    read_architecture_status,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight_sources import (
    validate_selected_requirement_evidence,
    verify_proposal_sources,
)
from solution_architect_ai.application.internal.architecture.proposal_preflight_validation import (
    effective_proposal_base,
    validate_imported_analysis,
    validate_proposal_binding,
    validate_proposal_model,
    validate_selected_basis,
)
from solution_architect_ai.application.internal.architecture.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.task_models import TaskArchitectureStatus
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureRepository,
    ArchitectureStore,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureModel


@dataclass(frozen=True)
class ProposalBasePins:
    version: int
    digest: str
    literal_base_head: str
    effective_base_head: str
    observed_head: str
    recorded_head: str
    base_main_sha: str
    requirement_refs: tuple[EntityRevision, ...]


@dataclass(frozen=True)
class VerifiedProposalBase:
    model: ArchitectureModel
    pins: ProposalBasePins


def require_same_proposal_base(expected: ProposalBasePins, current: ProposalBasePins) -> None:
    if expected != current:
        raise ArchitectureFailure(
            "proposal_base_changed",
            "Изменились Git HEAD или основания черновика. Требуется повторное рассмотрение.",
        )


def validate_expected_draft(
    revision: DraftRevision, digest: str, expected_version: int | None, expected_digest: str | None
) -> None:
    if (expected_version is not None and expected_version != revision.version) or (
        expected_digest is not None and expected_digest != digest
    ):
        raise ArchitectureFailure(
            "draft_version_conflict", "Reopen the current draft before proposing changes"
        )


class ProposalPreflight:
    def __init__(
        self,
        context: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        repository: ArchitectureRepository,
        sources: SourcePinService,
    ) -> None:
        self._task: ArchitectureTaskContext = context
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRepository = repository
        self._sources: SourcePinService = sources

    async def load(
        self,
        expected_version: int | None = None,
        expected_digest: str | None = None,
        requirement_ref: EntityRevision | None = None,
        view_id: UUID | None = None,
    ) -> VerifiedProposalBase:
        status: TaskArchitectureStatus = await read_architecture_status(
            self._task, self._repository
        )
        validate_proposal_binding(status, self._task.binding)
        store: ArchitectureStore
        async with self._task.store_context.open() as store:
            revision: DraftRevision | None = await store.current(self._task.binding.task_id)
            if revision is None:
                raise ArchitectureFailure(
                    "proposal_draft_missing",
                    "Create a valid current draft before proposing changes",
                )
            model: ArchitectureModel = validate_proposal_model(
                revision,
                self._codec.decode(revision.canonical_json or revision.raw_json),
                status.binding,
            )
            effective: str = effective_proposal_base(status, revision)
            digest: str = sha256((revision.canonical_json or "").encode("utf-8")).hexdigest()
            validate_expected_draft(revision, digest, expected_version, expected_digest)
            refs: tuple[EntityRevision, ...] = await self._verify_analysis(
                store, model, requirement_ref
            )
            issues: tuple[ValidationIssue, ...] = await store.validate_registered_revisions(
                status.binding.workspace_id, model
            )
            if issues:
                raise ArchitectureFailure(
                    "proposal_revision_conflict", "Draft revision references cannot be verified"
                )
        validate_selected_basis(model, status.binding.task_id, requirement_ref, view_id)
        if requirement_ref is not None:
            validate_selected_requirement_evidence(model, requirement_ref)
        await self.verify(model)
        # The validation above establishes that each head is non-null; retain
        # separate values so a published current draft keeps its literal parent.
        return VerifiedProposalBase(
            model,
            ProposalBasePins(
                revision.version,
                digest,
                revision.base_head or "",
                effective,
                status.observed_head or "",
                status.binding.head_sha or "",
                status.binding.base_main_sha or "",
                refs,
            ),
        )

    async def _verify_analysis(
        self,
        store: ArchitectureStore,
        model: ArchitectureModel,
        requirement_ref: EntityRevision | None,
    ) -> tuple[EntityRevision, ...]:
        if model.analysis is None:
            raise ArchitectureFailure(
                "proposal_analysis_invalid", "Import a completed analysis cycle first"
            )
        try:
            revision: DraftRevision = await store.analysis_revision(
                self._task.binding.task_id, model.analysis.run_id, model.analysis.cycle
            )
        except Missing:
            raise ArchitectureFailure(
                "proposal_analysis_invalid", "The analysis has no imported immutable binding"
            ) from None
        frozen: ArchitectureModel = validate_proposal_model(
            revision,
            self._codec.decode(revision.canonical_json or revision.raw_json),
            self._task.binding,
        )
        return validate_imported_analysis(model, frozen, requirement_ref)

    async def verify(self, model: ArchitectureModel) -> None:
        """Recheck original bytes and parse before returning protected quotations."""
        if model.workspace_id != self._task.binding.workspace_id or (
            model.scope is not None and model.scope.task_id != self._task.binding.task_id
        ):
            raise ArchitectureFailure(
                "proposal_scope_mismatch", "Proposal belongs to another task scope"
            )
        await verify_proposal_sources(model, self._task.scope, self._sources)
