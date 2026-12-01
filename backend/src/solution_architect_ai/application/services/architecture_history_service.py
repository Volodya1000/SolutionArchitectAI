from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.architecture_reads import (
    read_architecture_status,
    read_authorized_revision,
    read_draft,
)
from solution_architect_ai.application.internal.architecture.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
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
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureRepository,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


class ArchitectureHistoryService:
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

    async def status(self) -> TaskArchitectureStatus:
        return await read_architecture_status(self._task, self._repository)

    def _envelope(self, revision: Revision) -> GitRevisionEnvelope:
        return GitRevisionEnvelope(
            task_id=self._task.binding.task_id,
            commit_sha=revision.sha,
            tree_sha=revision.tree_sha,
            model_digest=revision.model_digest,
        )

    async def read_revision(self, sha: str) -> RevisionView:
        revision: Revision = await read_authorized_revision(self._task, self._repository, sha)
        return RevisionView(
            revision=self._envelope(revision),
            parent_shas=revision.parent_shas,
            commit_bytes=revision.commit_bytes,
            model=revision.model,
        )

    async def diff(self, from_sha: str, to_sha: str) -> ModelDiff:
        await read_authorized_revision(self._task, self._repository, from_sha)
        await read_authorized_revision(self._task, self._repository, to_sha)
        return await self._repository.diff(self._task.scope, from_sha, to_sha)

    async def artifact(self, sha: str, artifact: ArtifactKind) -> GitArtifactView:
        revision: Revision = await read_authorized_revision(self._task, self._repository, sha)
        return GitArtifactView(
            artifact=artifact, revision=self._envelope(revision), model=revision.model
        )

    async def revision_source(
        self, sha: str, source_id: UUID, part: SourcePart
    ) -> DocumentVersionView | StoredParse | SourceContent:
        revision: Revision = await read_authorized_revision(self._task, self._repository, sha)
        return await self._read_source(revision.model, source_id, part)

    async def draft_source(
        self, version: int, source_id: UUID, part: SourcePart
    ) -> DocumentVersionView | StoredParse | SourceContent:
        draft: DraftView = await read_draft(
            self._task.store_context, self._codec, self._task.binding.task_id, version
        )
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
        return await self._sources.read_pinned_source(self._task.scope, pin, part)
