from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.publication.publication_mapping import (
    operation_view,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    read_architecture_status,
    read_authorized_revision,
    read_draft,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    ArtifactKind,
    DraftHistoryEntry,
    GitArtifactView,
    GitRevisionEnvelope,
    PublicationHistoryEntry,
    RepositoryHistory,
    RevisionFile,
    RevisionFiles,
    RevisionView,
    SourceContent,
    SourcePart,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
)
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.publication_models import PublishDraft
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import ModelFile, Revision
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_repository_protocols import (
    ArchitectureRevisionReader,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureReadStore,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


class ArchitectureHistoryService:
    def __init__(
        self,
        context: ArchitectureTaskContext[ArchitectureReadStore],
        codec: ArchitectureCodec,
        repository: ArchitectureRevisionReader,
        sources: SourcePinService,
    ) -> None:
        self._task: ArchitectureTaskContext[ArchitectureReadStore] = context
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRevisionReader = repository
        self._sources: SourcePinService = sources

    async def status(self) -> TaskArchitectureStatus:
        return await read_architecture_status(self._task, self._repository)

    async def history(self) -> RepositoryHistory:
        status: TaskArchitectureStatus = await self.status()
        store: ArchitectureReadStore
        async with self._task.store_context.open() as store:
            drafts: tuple[DraftRevision, ...] = await store.publication.draft_revisions(
                self._task.binding.task_id
            )
            operations: tuple[ArchitectureOperation, ...] = await store.publication.task_operations(
                self._task.binding.task_id
            )
        main: str | None = None
        if status.binding.base_main_sha is not None:
            main = await self._repository.read_head(self._task.scope, "refs/heads/main")
        return RepositoryHistory(
            status=status,
            observed_main_head=main,
            drafts=tuple(
                DraftHistoryEntry(
                    version=draft.version,
                    base_head=draft.base_head,
                    model_digest=sha256(draft.canonical_json.encode()).hexdigest()
                    if draft.canonical_json is not None
                    else None,
                    valid=draft.validation.valid,
                    author_name=draft.author_name,
                    created_at=draft.created_at,
                )
                for draft in drafts
            ),
            publications=tuple(
                PublicationHistoryEntry(
                    observed_head=operation.evidence.head_sha if operation.evidence else None,
                    reason=PublishDraft.model_validate_json(operation.intent.command_json).reason,
                    author_name=operation.intent.actor.name,
                    created_at=operation.intent.created_at,
                    operation=operation_view(operation),
                )
                for operation in operations
                if operation.intent.command_kind == CommandKind.PUBLISH_DRAFT
            ),
        )

    async def files(self, sha: str) -> RevisionFiles:
        revision: Revision = await read_authorized_revision(self._task, self._repository, sha)
        files: tuple[ModelFile, ...] = await self._repository.read_files(self._task.scope, sha)
        return RevisionFiles(
            revision=self._envelope(revision),
            files=tuple(RevisionFile(path=file.path, content=file.content) for file in files),
        )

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
