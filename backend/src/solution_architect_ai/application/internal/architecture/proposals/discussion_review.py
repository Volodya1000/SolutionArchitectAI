"""Admission and final comparison of the same approved discussion snapshot."""

from dataclasses import dataclass, replace
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StorageUnavailable
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.models.inbound.brd_addendum_models import BrdAddendumView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.discussion_basis import (
    DiscussionBasis,
    DiscussionSelection,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RequirementRefinement,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    DocumentVersionReader,
    WorkspaceDocumentReader,
)
from solution_architect_ai.application.protocols.outbound.document_protocols import FileStorage
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisRisk,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def _canonical_answer(answer: AnalysisAnswer) -> AnalysisAnswer:
    return replace(
        answer,
        requirement_ids=tuple(sorted(answer.requirement_ids)),
        source_versions=tuple(sorted(answer.source_versions, key=lambda item: item.version_id)),
    )


def verify_import(snapshot: AnalysisSnapshot, approved: RequirementRefinement) -> None:
    # Verification and independent changes to mitigation do not necessarily advance the cycle.
    analysis: ClarificationView = approved.basis.analysis
    if (snapshot.run_id, snapshot.history_id, snapshot.cycle) != (
        analysis.run_id,
        analysis.history_id,
        analysis.cycle,
    ):
        raise ArchitectureFailure(
            "proposal_analysis_changed", "Импортируйте актуальный цикл анализа"
        )
    imported: set[tuple[UUID, int, str]] = {
        (q.id, q.revision, q.status)
        for q in snapshot.questions
        if approved.basis.requirement_id in q.requirement_ids
    }
    if imported != {(q.id, q.revision, q.status) for q in analysis.questions}:
        raise ArchitectureFailure("proposal_analysis_changed", "Вопросы в модели устарели")
    questions: set[UUID] = {q.id for q in analysis.questions}
    if {
        a.decision_id: _canonical_answer(a) for a in snapshot.answers if a.question_id in questions
    } != {d.decision_id: _canonical_answer(d.to_analysis_answer()) for d in analysis.decisions}:
        raise ArchitectureFailure("proposal_decision_changed", "Обновите анализ решений в модели")
    for risk in analysis.risks:
        if (
            AnalysisRisk(
                risk.id,
                risk.decision_id,
                risk.consequences,
                risk.mitigation,
                risk.status,
                risk.resolution_reason,
            )
            not in snapshot.risks
        ):
            raise ArchitectureFailure("proposal_risk_changed", "Обновите анализ рисков в модели")


@dataclass(frozen=True)
class DiscussionFiles:
    documents: WorkspaceDocumentReader
    storage: FileStorage

    async def verify(
        self,
        basis: DiscussionBasis,
        workspace_id: UUID,
        task_id: UUID,
        *,
        locked: DocumentVersionReader | None = None,
    ) -> None:
        try:
            for source in basis.source_versions:
                version: DocumentVersionView = (
                    await locked.get_version(source.version_id)
                    if locked is not None
                    else await self.documents.get_version_in_workspace(
                        source.version_id, workspace_id
                    )
                )
                if version.task_id != task_id or version.sha256 != source.sha256:
                    raise Missing("document_version")
                await self.storage.read(version.storage_key, version.size, source.sha256)
        except (Missing, DocumentFailure, StorageUnavailable, OSError):
            raise ArchitectureFailure(
                "proposal_source_changed", "Не удалось проверить исходный документ редакции"
            ) from None
        if basis.addendum is not None:
            await self._verify_addendum(basis.addendum)

    async def _verify_addendum(self, artifact: BrdAddendumView) -> None:
        try:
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
        verify_import(model.analysis, basis.refinement)
        await self.files.verify(basis, self.workspace_id, self.task_id)
        return basis

    async def verify_locked(self, store: ProposalStore, record: ProposalRecord) -> None:
        await compare_discussion(store, record, lock=True)
        if record.view.discussion is not None:
            # Recheck immutable bytes after waiting for writers, using the same SQL session.
            await self.files.verify(
                record.view.discussion,
                self.workspace_id,
                self.task_id,
                locked=store.discussion_documents,
            )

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
