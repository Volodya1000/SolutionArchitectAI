from typing import Annotated
from uuid import UUID

from pydantic import Field, TypeAdapter
from sqlalchemy import Result, Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    AddendumRefinementBasis,
    BrdAddendumView,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementBasis,
    RequirementRefinement,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    DecisionRow,
    QuestionLinkRow,
    QuestionRevisionRow,
    QuestionRow,
)
from solution_architect_ai.persistence.discussions.requirement_refinement_models import (
    RequirementRefinementRow,
)
from solution_architect_ai.persistence.discussions.requirement_refinements import (
    SqlRequirementRefinementStore,
    refinement_view,
)
from solution_architect_ai.persistence.documents.brd_addendum_models import BrdAddendumRow
from solution_architect_ai.persistence.documents.document_models import DocumentVersionRow
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import read_stored_json, read_stored_json_value


class SqlAlchemyBrdAddendumStore:
    def __init__(self, session: AsyncSession, *, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = actor.task_id
        self.actor: ActorContext = actor

    async def lock_task(self) -> None:
        row: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(TaskRow.id == self.task_id).with_for_update(read=True)
        )
        if row is None:
            raise Missing("task")

    async def list_basis(self, *, lock: bool = False) -> list[AddendumBasis]:
        if lock:
            # The same run-before-decision order as clarification commands, including
            # manual answers from another analysis that shares a question revision.
            await self.session.scalars(
                select(ExtractionRow)
                .where(ExtractionRow.task_id == self.task_id)
                .order_by(ExtractionRow.id)
                .with_for_update()
            )
        query: Select[DecisionRow, QuestionRevisionRow, QuestionLinkRow] = (
            select(DecisionRow, QuestionRevisionRow, QuestionLinkRow)
            .join(QuestionRow, QuestionRow.id == DecisionRow.question_id)
            .join(
                QuestionRevisionRow,
                (
                    (QuestionRevisionRow.question_id == DecisionRow.question_id)
                    & (QuestionRevisionRow.revision == DecisionRow.question_revision)
                ),
            )
            .join(
                QuestionLinkRow,
                (
                    (QuestionLinkRow.run_id == DecisionRow.run_id)
                    & (QuestionLinkRow.question_id == DecisionRow.question_id)
                ),
            )
            .where(QuestionRow.task_id == self.task_id)
            .order_by(DecisionRow.id)
        )
        rows: Result[
            DecisionRow, QuestionRevisionRow, QuestionLinkRow
        ] = await self.session.execute(query.with_for_update(of=DecisionRow) if lock else query)
        return [basis_view(decision, question, link) for decision, question, link in rows]

    async def get_operation(self, operation_id: UUID, digest: str) -> BrdAddendumView | None:
        await guard_operation_scope(
            self.session,
            "brd-addendum",
            operation_id,
            select(BrdAddendumRow.operation_id).where(
                BrdAddendumRow.operation_id == operation_id,
                BrdAddendumRow.task_id != self.task_id,
            ),
        )
        row: BrdAddendumRow | None = await self.session.scalar(
            select(BrdAddendumRow).where(
                BrdAddendumRow.task_id == self.task_id,
                BrdAddendumRow.operation_id == operation_id,
            )
        )
        if row is None:
            return None
        if row.payload_digest != digest:
            raise BrdAddendumConflict("addendum_payload_mismatch")
        return read_stored_json(
            BrdAddendumView,
            row.snapshot_json,
            failure=StoredExtractionCorrupt("stored_addendum_corrupt"),
        )

    async def save(self, view: BrdAddendumView, digest: str) -> BrdAddendumView:
        self.session.add(
            BrdAddendumRow(
                id=view.id,
                task_id=self.task_id,
                operation_id=view.operation_id,
                source_version_id=view.source_version_id,
                created_at=view.created_at,
                payload_digest=digest,
                snapshot_json=view.model_dump_json(),
                installed=False,
            )
        )
        await self.session.flush()
        return view

    async def list_addendums(self, version_id: UUID) -> list[BrdAddendumView]:
        return [
            read_stored_json(
                BrdAddendumView,
                row.snapshot_json,
                failure=StoredExtractionCorrupt("stored_addendum_corrupt"),
            )
            for row in await self.session.scalars(
                select(BrdAddendumRow)
                .where(
                    BrdAddendumRow.task_id == self.task_id,
                    BrdAddendumRow.source_version_id == version_id,
                    BrdAddendumRow.installed.is_(True),
                )
                .order_by(BrdAddendumRow.created_at, BrdAddendumRow.id)
            )
        ]

    async def installed(self, operation_id: UUID) -> bool:
        return bool(
            await self.session.scalar(
                select(BrdAddendumRow.installed).where(
                    BrdAddendumRow.task_id == self.task_id,
                    BrdAddendumRow.operation_id == operation_id,
                )
            )
        )

    async def install(self, operation_id: UUID) -> None:
        row: BrdAddendumRow | None = await self.session.scalar(
            select(BrdAddendumRow).where(
                BrdAddendumRow.task_id == self.task_id, BrdAddendumRow.operation_id == operation_id
            )
        )
        if row is None:
            raise Missing("addendum")
        row.installed = True
        await self.session.flush()

    async def source_current(self, version_id: UUID) -> bool:
        version: DocumentVersionRow | None = await self.session.scalar(
            select(DocumentVersionRow).where(
                DocumentVersionRow.task_id == self.task_id,
                DocumentVersionRow.version_id == version_id,
            )
        )
        if version is None:
            raise Missing("source_version")
        latest: UUID | None = await self.session.scalar(
            select(DocumentVersionRow.version_id)
            .where(
                DocumentVersionRow.task_id == self.task_id,
                DocumentVersionRow.file_id == version.file_id,
            )
            .order_by(DocumentVersionRow.uploaded_at.desc(), DocumentVersionRow.version_id)
            .limit(1)
        )
        return latest == version_id

    async def list_refinements(self) -> list[AddendumRefinementBasis]:
        rows: list[RequirementRefinementRow] = list(
            await self.session.scalars(
                select(RequirementRefinementRow)
                .where(RequirementRefinementRow.task_id == self.task_id)
                .order_by(RequirementRefinementRow.revision)
            )
        )
        latest: dict[tuple[UUID, UUID], RequirementRefinementRow] = {}
        for row in rows:
            latest[(row.run_id, row.requirement_id)] = row
        eligible: list[AddendumRefinementBasis] = []
        for row in latest.values():
            refinement: RequirementRefinement = refinement_view(row)
            current: RefinementBasis = await SqlRequirementRefinementStore(
                self.session, self.actor
            ).basis(refinement.chat_id)
            anchors_current: bool = all(
                anchor in current.related_refinements
                for anchor in refinement.basis.related_refinements
            )
            if (
                current.sources_current
                and current.analysis == refinement.basis.analysis
                and anchors_current
            ):
                eligible.append(AddendumRefinementBasis(refinement=refinement))
        return eligible


def basis_view(
    decision: DecisionRow,
    revision: QuestionRevisionRow,
    link: QuestionLinkRow,
) -> AddendumBasis:
    question: ClarificationQuestion = read_stored_json(
        ClarificationQuestion,
        revision.snapshot_json,
        failure=StoredExtractionCorrupt("stored_question_corrupt"),
    )
    question.requirement_ids = read_stored_json_value(
        TypeAdapter(Annotated[list[UUID], Field(min_length=1)]),
        link.requirement_ids_json,
        failure=StoredExtractionCorrupt("stored_question_corrupt"),
    )
    # Reused question revisions retain their history snapshot; the answer's run owns its pins.
    if link.sources_json is not None:
        question.sources = read_stored_json_value(
            TypeAdapter(list[SourceRef]),
            link.sources_json,
            failure=StoredExtractionCorrupt("stored_question_corrupt"),
        )
    return AddendumBasis(
        decision=read_stored_json(
            DecisionResult,
            decision.snapshot_json,
            failure=StoredExtractionCorrupt("stored_decision_corrupt"),
        ),
        question=question,
    )
