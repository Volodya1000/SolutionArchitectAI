"""Admission and final comparison of the same approved discussion snapshot."""

from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StorageUnavailable
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RequirementRefinement,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    WorkspaceDocumentReader,
)
from solution_architect_ai.application.protocols.outbound.document_protocols import FileStorage
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def _sources(basis: DiscussionBasis) -> tuple[SourceRef, ...]:
    refinements: list[RequirementRefinement] = [basis.refinement]
    sources: list[SourceRef] = []
    if basis.addendum:
        refinements.extend(item.refinement for item in basis.addendum.refinements)
        for item in basis.addendum.basis:
            sources.extend(item.question.sources)
    for refinement in refinements:
        sources.extend(refinement.basis.sources)
        for anchor in refinement.basis.related_refinements:
            sources.extend(anchor.source_versions)
    return tuple(sources)


@dataclass(frozen=True)
class DiscussionFiles:
    documents: WorkspaceDocumentReader
    storage: FileStorage

    async def verify(self, basis: DiscussionBasis, workspace_id: UUID, task_id: UUID) -> None:
        versions: dict[UUID, DocumentVersionView] = {}
        try:
            for source in _sources(basis):
                if source.version_id is None:
                    raise Missing("document_version")
                if source.version_id not in versions:
                    versions[source.version_id] = await self.documents.get_version_in_workspace(
                        source.version_id, workspace_id
                    )
                    await self.documents.read_in_workspace(source.version_id, workspace_id)
                version: DocumentVersionView = versions[source.version_id]
                if (version.task_id, version.file_id, version.sha256) != (
                    task_id,
                    source.file_id,
                    source.sha256,
                ):
                    raise Missing("document_version")
        except (Missing, DocumentFailure, StorageUnavailable, OSError):
            raise ArchitectureFailure(
                "proposal_source_changed", "Не удалось проверить исходный документ редакции"
            ) from None
        if basis.addendum is not None:
            try:
                artifact = basis.addendum
                content: bytes = await self.storage.read(
                    artifact.storage_key, artifact.size, artifact.sha256
                )
                if content != artifact.text.encode():
                    raise Missing("addendum")
            except (Missing, DocumentFailure, StorageUnavailable, OSError):
                raise ArchitectureFailure(
                    "proposal_addendum_changed", "Не удалось проверить выбранный файл дополнения"
                ) from None


@dataclass(frozen=True)
class DiscussionReview:
    context: StoreContext[ProposalStore]
    files: DiscussionFiles
    workspace_id: UUID
    task_id: UUID

    async def prepare(
        self, chat_id: UUID, selection: DiscussionSelection, model: ArchitectureModel
    ) -> DiscussionBasis:
        if model.analysis is None or model.analysis.run_id != selection.run_id:
            raise ArchitectureFailure(
                "proposal_analysis_changed", "Импортируйте анализ согласованной редакции"
            )
        store: ProposalStore
        async with self.context.open() as store:
            basis: DiscussionBasis = await store.discussion_basis(chat_id, selection)
        if model.analysis.cycle != basis.refinement.basis.analysis.cycle:
            raise ArchitectureFailure(
                "proposal_analysis_changed", "Цикл анализа отличается от согласованной редакции"
            )
        await self.files.verify(basis, self.workspace_id, self.task_id)
        return basis

    async def check_current(self, record: ProposalRecord) -> None:
        store: ProposalStore
        async with self.context.open() as store:
            await compare_discussion(store, record, lock=False)
        if record.view.discussion is not None:
            await self.files.verify(record.view.discussion, self.workspace_id, self.task_id)


async def compare_discussion(store: ProposalStore, record: ProposalRecord, *, lock: bool) -> None:
    saved: DiscussionBasis | None = record.view.discussion
    if saved is None:
        return
    current: DiscussionBasis = await store.discussion_basis(
        record.view.chat_id, saved.selection, lock=lock
    )
    if current != saved:
        raise ArchitectureFailure(
            "proposal_refinement_changed", "Изменилось согласованное основание предложения"
        )
