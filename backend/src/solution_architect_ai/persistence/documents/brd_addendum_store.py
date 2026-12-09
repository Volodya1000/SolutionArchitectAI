from uuid import UUID

from sqlalchemy import Result, Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.brd_addendum_errors import BrdAddendumConflict
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    BrdAddendumView,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    DecisionRow,
    QuestionRevisionRow,
    QuestionRow,
)
from solution_architect_ai.persistence.documents.brd_addendum_models import BrdAddendumRow
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import read_stored_json


class SqlAlchemyBrdAddendumStore:
    def __init__(self, session: AsyncSession, *, task_id: UUID) -> None:
        self.session: AsyncSession = session
        self.task_id: UUID = task_id

    async def lock_task(self) -> None:
        row: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(TaskRow.id == self.task_id).with_for_update()
        )
        if row is None:
            raise Missing("task")

    async def list_basis(self, *, lock: bool = False) -> list[AddendumBasis]:
        query: Select[DecisionRow, QuestionRevisionRow] = (
            select(DecisionRow, QuestionRevisionRow)
            .join(QuestionRow, QuestionRow.id == DecisionRow.question_id)
            .join(
                QuestionRevisionRow,
                (
                    (QuestionRevisionRow.question_id == DecisionRow.question_id)
                    & (QuestionRevisionRow.revision == DecisionRow.question_revision)
                ),
            )
            .where(QuestionRow.task_id == self.task_id)
            .order_by(DecisionRow.id)
        )
        rows: Result[DecisionRow, QuestionRevisionRow] = await self.session.execute(
            query.with_for_update(of=DecisionRow) if lock else query
        )
        return [
            AddendumBasis(
                decision=read_stored_json(
                    DecisionResult,
                    decision.snapshot_json,
                    failure=StoredExtractionCorrupt("stored_decision_corrupt"),
                ),
                question=read_stored_json(
                    ClarificationQuestion,
                    question.snapshot_json,
                    failure=StoredExtractionCorrupt("stored_question_corrupt"),
                ),
            )
            for decision, question in rows
        ]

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
                )
                .order_by(BrdAddendumRow.created_at, BrdAddendumRow.id)
            )
        ]
