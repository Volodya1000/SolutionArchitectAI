from dataclasses import dataclass, replace
from hashlib import sha256
from uuid import UUID

from pydantic import TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.proposal_errors import (
    DraftVersionConflict,
    ProposalBaseChanged,
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.initial.context import first_context
from solution_architect_ai.application.internal.architecture.initial.mitigations import (
    current_mitigations,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    require_replaceable,
)
from solution_architect_ai.application.internal.architecture.proposals.discussion_review import (
    DiscussionReview,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight_sources import (
    validate_selected_requirement_evidence,
    verify_proposal_sources,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight_validation import (
    effective_proposal_base,
    validate_imported_analysis,
    validate_proposal_binding,
    validate_proposal_model,
    validate_selected_basis,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    observe_architecture_status,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.clarification_models import RiskView
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
from solution_architect_ai.application.models.inbound.task_models import TaskArchitectureStatus
from solution_architect_ai.application.models.outbound.analysis_models import AnalysisSnapshotInput
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
    ArchitectureReadStore,
    CurrentAnalysisReader,
)
from solution_architect_ai.application.protocols.outbound.sketch_store_protocols import SketchStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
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
    mitigations: tuple[RiskView, ...] = ()


def require_same_proposal_base(expected: ProposalBasePins, current: ProposalBasePins) -> None:
    if expected != current:
        raise ProposalBaseChanged()


def _validate_expected_draft(
    revision: DraftRevision, digest: str, expected_version: int | None, expected_digest: str | None
) -> None:
    if (expected_version is not None and expected_version != revision.version) or (
        expected_digest is not None and expected_digest != digest
    ):
        raise DraftVersionConflict("Reopen the current draft before proposing changes")


def _base_pins(
    status: TaskArchitectureStatus, revision: DraftRevision, refs: tuple[EntityRevision, ...]
) -> ProposalBasePins:
    effective: str = effective_proposal_base(status, revision)
    return ProposalBasePins(
        revision.version,
        sha256((revision.canonical_json or "").encode("utf-8")).hexdigest(),
        revision.base_head or "",
        effective,
        status.observed_head or "",
        status.binding.head_sha or "",
        status.binding.base_main_sha or "",
        refs,
    )


class ProposalPreflight:
    def __init__(
        self,
        task: ArchitectureTaskContext[ArchitectureProposalReader],
        codec: ArchitectureCodec,
        repository: ArchitectureRepository,
        sources: SourcePinService,
        sketches: StoreContext[SketchStore] | None = None,
        discussions: DiscussionReview | None = None,
    ) -> None:
        self._task: ArchitectureTaskContext[ArchitectureProposalReader] = task
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRepository = repository
        self._sources: SourcePinService = sources
        self._sketches: StoreContext[SketchStore] | None = sketches
        self._discussions: DiscussionReview | None = discussions

    @property
    def discussions(self) -> DiscussionReview:
        if self._discussions is None:
            raise ArchitectureFailure("discussion_unavailable", "Согласованные редакции недоступны")
        return self._discussions

    async def load_sketch(self, sketch_id: UUID) -> SketchView:
        if self._sketches is None:
            raise ArchitectureFailure("sketch_unavailable", "Эскизы недоступны")
        store: SketchStore
        async with self._sketches.open() as store:
            sketch: SketchView
            sketch, _ = await store.get(sketch_id)
        return sketch

    async def _status(self, store: ArchitectureReadStore) -> TaskArchitectureStatus:
        status: TaskArchitectureStatus = await store.publication.architecture_status(
            self._task.binding.workspace_id
        )
        status = await observe_architecture_status(status, self._task.scope, self._repository)
        validate_proposal_binding(status, self._task.binding)
        return status

    async def verify_admission(self, store: ArchitectureReadStore, pins: ProposalBasePins) -> None:
        status: TaskArchitectureStatus = await self._status(store)
        current: DraftRevision | None = await store.current(self._task.binding.task_id, lock=True)
        if current is None:
            raise ProposalBaseChanged()
        require_same_proposal_base(pins, _base_pins(status, current, pins.requirement_refs))

    async def load(
        self,
        expected_version: int | None = None,
        expected_digest: str | None = None,
        requirement_ref: EntityRevision | None = None,
        view_id: UUID | None = None,
    ) -> VerifiedProposalBase:
        store: ArchitectureProposalReader
        async with self._task.store_context.open() as store:
            status: TaskArchitectureStatus = await self._status(store)
            revision: DraftRevision | None = await store.current(self._task.binding.task_id)
            if revision is None:
                raise ProposalFailure(
                    ProposalErrorCode.DRAFT_MISSING,
                    "Create a valid current draft before proposing changes",
                )
            model: ArchitectureModel = validate_proposal_model(
                revision,
                self._codec.decode(revision.canonical_json or revision.raw_json),
                status.binding,
            )
            pins: ProposalBasePins = _base_pins(status, revision, ())
            _validate_expected_draft(revision, pins.digest, expected_version, expected_digest)
            refs: tuple[EntityRevision, ...] = await self._verify_analysis(
                store, model, requirement_ref
            )
            issues: tuple[ValidationIssue, ...] = await store.validate_registered_revisions(
                status.binding.workspace_id, model
            )
            if issues:
                raise ProposalFailure(
                    ProposalErrorCode.REVISION_CONFLICT,
                    "Draft revision references cannot be verified",
                )
        validate_selected_basis(model, status.binding.task_id, requirement_ref, view_id)
        if requirement_ref is not None:
            validate_selected_requirement_evidence(model, requirement_ref)
        await self.verify(model)
        return VerifiedProposalBase(model, replace(pins, requirement_refs=refs))

    async def _verify_analysis(
        self,
        store: ArchitectureProposalReader,
        model: ArchitectureModel,
        requirement_ref: EntityRevision | None,
    ) -> tuple[EntityRevision, ...]:
        if model.analysis is None:
            raise ProposalFailure(
                ProposalErrorCode.ANALYSIS_INVALID, "Import a completed analysis cycle first"
            )
        try:
            revision: DraftRevision = await store.analysis_revision(
                self._task.binding.task_id, model.analysis.run_id, model.analysis.cycle
            )
        except Missing:
            raise ProposalFailure(
                ProposalErrorCode.ANALYSIS_INVALID, "The analysis has no imported immutable binding"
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
            raise ProposalFailure(
                ProposalErrorCode.SCOPE_MISMATCH, "Proposal belongs to another task scope"
            )
        await verify_proposal_sources(model, self._task.scope, self._sources)

    async def verify_first_design(
        self,
        store: CurrentAnalysisReader,
        model: ArchitectureModel,
        command: StartFirstDesign | StartDialogue,
    ) -> tuple[RiskView, ...]:
        snapshot: AnalysisSnapshot | None = model.analysis
        if snapshot is None or snapshot.digest != command.analysis_digest:
            raise ProposalBaseChanged()
        if isinstance(command, StartFirstDesign):
            if command.replace_existing:
                require_replaceable(model)
            elif any((model.objects, model.views, model.relationships, model.folders)):
                raise ProposalBaseChanged()
        current: AnalysisSnapshotInput = await store.analysis_input(
            self._task.binding.task_id,
            model.workspace_id,
            ImportAnalysis(
                operation_id=command.operation_id,
                expected_version=command.expected_version,
                run_id=snapshot.run_id,
                expected_cycle=snapshot.cycle,
                expected_resume_version=snapshot.resume_version,
            ),
            latest=True,
        )
        for ref in snapshot.requirement_refs:
            validate_selected_requirement_evidence(model, ref)
        if isinstance(command, StartDialogue) and current.input_digest != snapshot.digest:
            raise ProposalBaseChanged()
        return current_mitigations(snapshot, current)

    async def initial_base(self, command: StartFirstDesign | StartDialogue) -> VerifiedProposalBase:
        current: VerifiedProposalBase = await self.load(
            command.expected_version, command.expected_digest
        )
        if (command.expected_base_head, command.expected_observed_head) != (
            current.pins.effective_base_head,
            current.pins.observed_head,
        ):
            raise ProposalBaseChanged()
        store: ArchitectureProposalReader
        async with self._task.store_context.open() as store:
            mitigations: tuple[RiskView, ...] = await self.verify_first_design(
                store, current.model, command
            )
        return replace(current, mitigations=mitigations)

    async def current_base(self, record: ProposalRecord) -> VerifiedProposalBase:
        if isinstance(record.command, StartFirstDesign):
            base: VerifiedProposalBase = await self.initial_base(record.command)
            if not isinstance(record.view.requirement, FirstDesignBasis):
                raise ProposalBaseChanged()
            if (
                first_context(
                    base.model, base.mitigations, record.view.requirement.previous
                ).input_digest
                != record.view.input_digest
            ):
                raise ProposalBaseChanged()
            return base
        if isinstance(record.command, StartDialogue):
            return await self.initial_base(record.command)
        if record.command.discussion is not None:
            await self.discussions.check_current(record)
        current: VerifiedProposalBase = await self.load(
            record.view.base_version,
            record.view.base_digest,
            EntityRevision(record.command.requirement_id, record.command.requirement_revision),
            record.view.view_id,
        )
        require_same_proposal_base(
            TypeAdapter(ProposalBasePins).validate_json(record.pins_json), current.pins
        )
        return current

    async def verify_record(self, record: ProposalRecord) -> ArchitectureModel:
        decoded: DecodedModel = self._codec.decode(record.base_json)
        if decoded.model is None:
            raise ProposalFailure(ProposalErrorCode.SNAPSHOT_CORRUPT, "Сохранённая база недоступна")
        await self.verify(decoded.model)
        return decoded.model
