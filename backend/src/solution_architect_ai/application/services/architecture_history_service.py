from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.revision_access import (
    read_authorized_revision,
)
from solution_architect_ai.application.internal.architecture.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    ArtifactKind,
    GitArtifactView,
    GitRevisionEnvelope,
    RevisionView,
    SourceContent,
    SourcePart,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


class ArchitectureHistoryService:
    def __init__(
        self,
        context: StoreContext[ArchitectureStore],
        binding: TaskBinding,
        repository: ArchitectureRepository,
        architecture_service: ArchitectureService,
        sources: SourcePinService,
    ) -> None:
        if (
            architecture_service.actor.task_id != binding.task_id
            or architecture_service.workspace_id != binding.workspace_id
        ):
            raise ValueError("History and draft service context must match")
        self.context: StoreContext[ArchitectureStore] = context
        self.binding: TaskBinding = binding
        self.repository: ArchitectureRepository = repository
        self.architecture_service: ArchitectureService = architecture_service
        self.sources: SourcePinService = sources
        self.scope: RepositoryScope = RepositoryScope(binding.workspace_id, binding.repository_id)

    async def status(self) -> TaskArchitectureStatus:
        store: ArchitectureStore
        async with self.context.open() as store:
            status: TaskArchitectureStatus = await store.publication.architecture_status(
                self.scope.workspace_id
            )
        observed: str | None = None
        if status.binding.branch_ref is not None and status.binding.head_sha is not None:
            observed = await self.repository.read_head(self.scope, status.binding.branch_ref)
        return replace(status, observed_head=observed)

    def _envelope(self, revision: Revision) -> GitRevisionEnvelope:
        return GitRevisionEnvelope(
            task_id=self.binding.task_id,
            commit_sha=revision.sha,
            tree_sha=revision.tree_sha,
            model_digest=revision.model_digest,
        )

    async def read_revision(self, sha: str) -> RevisionView:
        revision: Revision = await read_authorized_revision(
            self.context, self.binding, self.repository, self.scope, sha
        )
        return RevisionView(
            revision=self._envelope(revision),
            parent_shas=revision.parent_shas,
            commit_bytes=revision.commit_bytes,
            model=revision.model,
        )

    async def diff(self, from_sha: str, to_sha: str) -> ModelDiff:
        await read_authorized_revision(
            self.context, self.binding, self.repository, self.scope, from_sha
        )
        await read_authorized_revision(
            self.context, self.binding, self.repository, self.scope, to_sha
        )
        return await self.repository.diff(self.scope, from_sha, to_sha)

    async def artifact(self, sha: str, artifact: ArtifactKind) -> GitArtifactView:
        revision: Revision = await read_authorized_revision(
            self.context, self.binding, self.repository, self.scope, sha
        )
        return GitArtifactView(
            artifact=artifact, revision=self._envelope(revision), model=revision.model
        )

    async def revision_source(
        self, sha: str, source_id: UUID, part: SourcePart
    ) -> DocumentVersionView | StoredParse | SourceContent:
        revision: Revision = await read_authorized_revision(
            self.context, self.binding, self.repository, self.scope, sha
        )
        return await self._read_source(revision.model, source_id, part)

    async def draft_source(
        self, version: int, source_id: UUID, part: SourcePart
    ) -> DocumentVersionView | StoredParse | SourceContent:
        draft: DraftView = await self.architecture_service.get(version)
        if draft.model is None:
            raise ArchitectureFailure("draft_not_restorable", "Draft source cannot be resolved")
        return await self._read_source(draft.model, source_id, part)

    async def _read_source(
        self, model: ArchitectureModel, source_id: UUID, part: SourcePart
    ) -> DocumentVersionView | StoredParse | SourceContent:
        pin: SourcePin | None = next(
            (pin for pin in model.sources if pin.id == source_id and isinstance(pin, SourcePin)),
            None,
        )
        if pin is None:
            raise Missing("revision_source")
        if not (await self.sources.verify_source_pin(self.scope, pin)).verified:
            raise ArchitectureFailure(
                "source_pin_unverifiable", "Pinned evidence cannot be verified"
            )
        metadata: DocumentVersionView = (
            await self.sources.document_service.get_version_in_workspace(
                pin.version_id, self.scope.workspace_id
            )
        )
        if part == "metadata":
            return metadata
        if part == "parsed":
            return await self.sources.document_service.get_parse_in_workspace(
                pin.version_id, self.scope.workspace_id
            )
        content: bytes = await self.sources.document_service.read_in_workspace(
            pin.version_id, self.scope.workspace_id
        )
        return SourceContent(metadata, content)
