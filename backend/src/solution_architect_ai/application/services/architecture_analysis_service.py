from hashlib import sha256
from typing import Literal
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.analysis.analysis_mapping import (
    requirement_input,
    snapshot_model,
)
from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_mapping import (
    draft_view,
)
from solution_architect_ai.application.internal.context.actor_context import (
    ActorContext,
    ensure_can_write,
)
from solution_architect_ai.application.models.inbound.analysis_models import (
    AnalysisArtifactView,
    ImportAnalysis,
    RevisionEnvelope,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.publication_models import PublicationResult
from solution_architect_ai.application.models.outbound.analysis_models import AnalysisSnapshotInput
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureAnalysisStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
)
from solution_architect_ai.domain.architecture.requirements import Requirement


class ArchitectureAnalysisService:
    def __init__(
        self,
        architecture_store_context: StoreContext[ArchitectureAnalysisStore],
        architecture_codec: ArchitectureCodec,
        actor: ActorContext,
        scope: RepositoryScope,
        source_pin_service: SourcePinService,
    ) -> None:
        self.architecture_store_context: StoreContext[ArchitectureAnalysisStore] = (
            architecture_store_context
        )
        self.architecture_codec: ArchitectureCodec = architecture_codec
        self.actor: ActorContext = actor
        self.scope: RepositoryScope = scope
        self.source_pin_service: SourcePinService = source_pin_service

    async def import_analysis(self, command: ImportAnalysis) -> DraftView:
        task_id: UUID = self.actor.task_id
        ensure_can_write(self.actor)
        store: ArchitectureAnalysisStore
        async with self.architecture_store_context.open() as store:
            replay: DraftRevision | None = await store.find_analysis_import(
                task_id, self.scope.workspace_id, command
            )
            if replay is not None:
                return draft_view(replay, self.architecture_codec)
            observed: DraftRevision | None = await store.current(task_id)
            if (observed.version if observed else 0) != command.expected_version:
                # A concurrent identical operation may have committed since the first lookup.
                replay = await store.find_analysis_import(task_id, self.scope.workspace_id, command)
                if replay is not None:
                    return draft_view(replay, self.architecture_codec)
                raise ArchitectureFailure(
                    "draft_version_conflict", "Reopen the current draft before importing"
                )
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
                return draft_view(replay, self.architecture_codec)
            current: DraftRevision | None = await store.current(task_id, lock=True)
            model: ArchitectureModel = self._base_model(current)
            frozen: DraftRevision | None = await self._replay_frozen_cycle(
                store, task_id, command, selected, model
            )
            if frozen is not None:
                return draft_view(frozen, self.architecture_codec)
            requirements: list[Requirement] = []
            requirement: RequirementView
            for requirement in selected.clarification.requirements:
                requirements.append(
                    await store.register_requirement_revision(
                        self.scope.workspace_id, requirement_input(requirement, selected)
                    )
                )
            model = snapshot_model(model, selected, tuple(requirements), verification)
            revision: DraftRevision = await store.append_analysis_snapshot(
                task_id, self.scope.workspace_id, command, selected, model, self.architecture_codec
            )
            return draft_view(revision, self.architecture_codec)

    async def _replay_frozen_cycle(
        self,
        store: ArchitectureAnalysisStore,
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

    def _base_model(self, current: DraftRevision | None) -> ArchitectureModel:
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

    async def artifact(
        self, run_id: UUID, cycle: int, artifact: Literal["A-01", "A-06", "A-07"]
    ) -> AnalysisArtifactView:
        task_id: UUID = self.actor.task_id
        store: ArchitectureAnalysisStore
        async with self.architecture_store_context.open() as store:
            revision: DraftRevision = await store.analysis_revision(task_id, run_id, cycle)
            publications: tuple[
                PublicationResult, ...
            ] = await store.publication.draft_publications(task_id, revision.version)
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
            publications=publications,
        )
