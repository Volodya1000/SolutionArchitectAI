from dataclasses import replace
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid5

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.analysis_models import (
    AnalysisArtifactView,
    AnalysisSnapshotInput,
    ImportAnalysis,
    RevisionEnvelope,
)
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.application.models.extraction_models import RequirementView
from solution_architect_ai.application.models.source_models import SourceVerification
from solution_architect_ai.application.models.task_models import RepositoryScope
from solution_architect_ai.application.protocols.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.protocols.store_context_protocols import StoreContext
from solution_architect_ai.application.services.analysis_mapping import (
    freeze_analysis,
    requirement_input,
    source_pin_id,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.source_pin_service import SourcePinService
from solution_architect_ai.domain.architecture.checks import (
    CheckOrigin,
    CheckOutcome,
    CheckResult,
    Freshness,
)
from solution_architect_ai.domain.architecture.common import (
    Provenance,
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Source,
    SourcePin,
)
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import RequirementCategory


def source_check(result: SourceVerification) -> CheckResult:
    return CheckResult(
        id=uuid5(result.source_id, "analysis-source-check-v1"),
        subject="Source fragment evidence",
        basis="Server-owned immutable document metadata, original bytes and saved parse",
        result=result.result,
        details=result.details,
        quality=Quality(
            QualityStatus.CONFIRMED if result.verified else QualityStatus.VIOLATION,
            "This check verifies source evidence only",
        ),
        method=result.method,
        subject_refs=(SubjectRef(SubjectKind.SOURCE, result.source_id),),
        source_ids=(result.source_id,),
        input_digest=result.input_digest,
        validator_id=result.validator_id,
        validator_version=result.validator_version,
        evaluated_scope=(result.source_id,),
        freshness=Freshness.CURRENT,
        origin=CheckOrigin.ANALYSIS,
    )


def fact_kind(category: RequirementCategory) -> ObjectKind | None:
    return {
        RequirementCategory.DATA: ObjectKind.DATA,
        RequirementCategory.STAKEHOLDER: ObjectKind.ACTOR,
        RequirementCategory.SYSTEM_BOUNDARY: ObjectKind.SYSTEM,
    }.get(category)


def fact_object(fact: RequirementView, actor: ActorContext) -> ArchitectureObject:
    kind: ObjectKind | None = fact_kind(fact.category)
    if kind is None:
        raise ValueError("Expected an explicitly extracted fact")
    return ArchitectureObject(
        fact.id,
        fact.normalized_text,
        kind,
        Provenance(
            "source_fact",
            actor.name,
            tuple(source_pin_id(source) for source in fact.sources),
            (fact.original_text,),
        ),
    )


class ArchitectureAnalysisService:
    def __init__(
        self,
        architecture_store_context: StoreContext[ArchitectureStore],
        architecture_codec: ArchitectureCodec,
        actor: ActorContext,
        scope: RepositoryScope,
        source_pin_service: SourcePinService,
    ) -> None:
        self.architecture_store_context: StoreContext[ArchitectureStore] = (
            architecture_store_context
        )
        self.architecture_codec: ArchitectureCodec = architecture_codec
        self.actor: ActorContext = actor
        self.scope: RepositoryScope = scope
        self.source_pin_service: SourcePinService = source_pin_service
        self.architecture_service: ArchitectureService = ArchitectureService(
            architecture_store_context, architecture_codec, actor, scope.workspace_id
        )

    async def import_analysis(self, task_id: UUID, command: ImportAnalysis) -> DraftView:
        self.architecture_service.authorize(task_id, write=True)
        store: ArchitectureStore
        async with self.architecture_store_context.open() as store:
            replay: DraftRevision | None = await store.find_analysis_import(
                task_id, self.scope.workspace_id, command
            )
            if replay is not None:
                return self.architecture_service.view(replay)
            selected: AnalysisSnapshotInput = await store.analysis_input(
                task_id, self.scope.workspace_id, command
            )
        verification: tuple[
            SourceVerification, ...
        ] = await self.source_pin_service.verify_source_pins(self.scope, selected.sources)
        if any(not result.verified for result in verification):
            raise ArchitectureFailure(
                "source_pin_unverifiable", "Analysis source evidence could not be verified"
            )
        async with self.architecture_store_context.open() as store:
            replay = await store.find_analysis_import(task_id, self.scope.workspace_id, command)
            if replay is not None:
                return self.architecture_service.view(replay)
            current: DraftRevision | None = await store.current(task_id, lock=True)
            model: ArchitectureModel = self.base_model(current)
            frozen: DraftRevision | None = await self.replay_frozen_cycle(
                store, task_id, command, selected, model
            )
            if frozen is not None:
                return self.architecture_service.view(frozen)
            requirements: list[Requirement] = []
            facts: list[ArchitectureObject] = []
            requirement: RequirementView
            for requirement in selected.clarification.requirements:
                if fact_kind(requirement.category) is not None:
                    facts.append(fact_object(requirement, self.actor))
                else:
                    requirements.append(
                        await store.register_requirement_revision(
                            self.scope.workspace_id, requirement_input(requirement, selected)
                        )
                    )
            model = self.snapshot_model(
                model, selected, tuple(requirements), tuple(facts), verification
            )
            revision: DraftRevision = await store.append_analysis_snapshot(
                task_id, self.scope.workspace_id, command, selected, model, self.architecture_codec
            )
            return self.architecture_service.view(revision)

    async def replay_frozen_cycle(
        self,
        store: ArchitectureStore,
        task_id: UUID,
        command: ImportAnalysis,
        selected: AnalysisSnapshotInput,
        model: ArchitectureModel,
    ) -> DraftRevision | None:
        try:
            await store.analysis_revision(task_id, command.run_id, command.expected_cycle)
        except Missing:
            return None
        return await store.append_analysis_snapshot(
            task_id, self.scope.workspace_id, command, selected, model, self.architecture_codec
        )

    def base_model(self, current: DraftRevision | None) -> ArchitectureModel:
        if current is None:
            return ArchitectureModel(self.scope.workspace_id, "Accepted analysis")
        decoded: DecodedModel = self.architecture_codec.decode(
            current.canonical_json or current.raw_json
        )
        if decoded.model is None:
            raise ArchitectureFailure(
                "draft_not_restorable", "Correct the draft before importing analysis"
            )
        if decoded.model.workspace_id != self.scope.workspace_id:
            raise ArchitectureFailure(
                "workspace_mismatch", "Draft belongs to a different workspace"
            )
        return decoded.model

    def snapshot_model(
        self,
        model: ArchitectureModel,
        selected: AnalysisSnapshotInput,
        requirements: tuple[Requirement, ...],
        facts: tuple[ArchitectureObject, ...],
        verification: tuple[SourceVerification, ...],
    ) -> ArchitectureModel:
        checks: tuple[CheckResult, ...] = tuple(source_check(result) for result in verification)
        pending: CheckResult = CheckResult(
            uuid5(selected.extraction.id, f"architecture-not-run/{selected.clarification.cycle}"),
            "Architecture rules",
            "No architecture validator has run",
            CheckOutcome.NOT_RUN,
        )
        by_id: dict[UUID, ArchitectureObject] = {item.id: item for item in (*model.objects, *facts)}
        sources: dict[UUID, Source | SourcePin] = {
            pin.id: pin for pin in (*model.sources, *selected.sources)
        }
        requirement_records: dict[UUID, Requirement] = {
            requirement.id: requirement for requirement in (*model.requirements, *requirements)
        }
        candidate: ArchitectureModel = replace(
            model,
            requirements=tuple(requirement_records.values()),
            objects=tuple(by_id.values()),
            sources=tuple(sources.values()),
            analysis=freeze_analysis(selected, requirements, tuple(check.id for check in checks)),
        )
        invalidated: ArchitectureModel = invalidate_changes(model, candidate)
        check_records: dict[UUID, CheckResult] = {
            check.id: check for check in (*invalidated.checks, *checks, pending)
        }
        return replace(
            invalidated,
            checks=tuple(check_records.values()),
            check_report=replace(
                invalidated.check_report, method="not_run", check_ids=tuple(check_records)
            ),
        )

    async def artifact(
        self, task_id: UUID, run_id: UUID, cycle: int, artifact: Literal["A-01", "A-06", "A-07"]
    ) -> AnalysisArtifactView:
        self.architecture_service.authorize(task_id)
        store: ArchitectureStore
        async with self.architecture_store_context.open() as store:
            revision: DraftRevision = await store.analysis_revision(task_id, run_id, cycle)
        decoded: DecodedModel = self.architecture_codec.decode(revision.raw_json)
        if (
            decoded.model is None
            or decoded.model.analysis is None
            or revision.canonical_json is None
        ):
            raise ArchitectureFailure(
                "analysis_snapshot_corrupt", "Accepted analysis is not restorable"
            )
        return AnalysisArtifactView(
            artifact=artifact,
            revision=RevisionEnvelope(
                task_id=task_id,
                draft_version=revision.version,
                model_digest=sha256(revision.canonical_json.encode()).hexdigest(),
                analysis_id=run_id,
                cycle=cycle,
            ),
            model=decoded.model,
        )
