from uuid import UUID

from sqlalchemy import ScalarResult, Select, select

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.context.clarifications.mitigation import (
    mitigation_event,
    review_mitigation,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    DecisionResult,
    RiskView,
)
from solution_architect_ai.application.models.inbound.mitigation_review import (
    MitigationBasis,
    MitigationCommand,
    MitigationEvent,
    MitigationReview,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    DecisionRow,
    MitigationReviewRow,
    QuestionLinkRow,
    QuestionRow,
    RiskRow,
)
from solution_architect_ai.persistence.clarifications.clarification_queries import (
    ClarificationQueries,
)
from solution_architect_ai.persistence.clarifications.operation_log import command_digest
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import read_stored_json
from solution_architect_ai.persistence.tasks.store import SqlAlchemyTaskStore


def read_event(row: MitigationReviewRow) -> MitigationEvent:
    event: MitigationEvent = read_stored_json(
        MitigationEvent,
        row.event_json,
        failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
    )
    if (
        event.operation_id != row.operation_id
        or event.version != row.version
        or event.proposal.before.risk.id != row.risk_id
    ):
        raise StoredExtractionCorrupt("stored_extraction_corrupt")
    return event


class MitigationReviews:
    def __init__(self, queries: ClarificationQueries, risk_id: UUID) -> None:
        self.queries: ClarificationQueries = queries
        self.risk_id: UUID = risk_id

    async def _origin(self) -> UUID:
        if self.queries.actor.workspace_id is None:
            raise Missing("task")
        await SqlAlchemyTaskStore(self.queries.session, actor=self.queries.actor).resolve_task(
            self.queries.actor.task_id, self.queries.actor.id, self.queries.actor.workspace_id
        )
        run_id: UUID | None = await self.queries.session.scalar(
            select(DecisionRow.run_id)
            .join(RiskRow, RiskRow.decision_id == DecisionRow.id)
            .join(ExtractionRow, ExtractionRow.id == DecisionRow.run_id)
            .where(RiskRow.id == self.risk_id, ExtractionRow.task_id == self.queries.actor.task_id)
        )
        if run_id is None:
            raise Missing("risk")
        return run_id

    async def _current_question(self, row: DecisionRow, *, lock: bool) -> bool:
        # Another extraction in the same history may advance the identity without
        # acquiring our run lock. Hold its shared lock until the receipt commits.
        question: Select[int] = (
            select(QuestionRow.revision)
            .join(QuestionLinkRow, QuestionLinkRow.question_id == QuestionRow.id)
            .join(ClarificationRunRow, ClarificationRunRow.run_id == QuestionLinkRow.run_id)
            .where(
                QuestionRow.id == row.question_id,
                QuestionRow.task_id == self.queries.actor.task_id,
                QuestionRow.history_id == ClarificationRunRow.history_id,
                QuestionLinkRow.run_id == row.run_id,
                QuestionLinkRow.revision == row.question_revision,
            )
        )
        if lock:
            question = question.with_for_update(read=True, of=QuestionRow)
        return await self.queries.session.scalar(question) == row.question_revision

    async def _load(self, *, write: bool = False) -> tuple[MitigationReview, RiskRow]:
        # Share the decision lock across reads so the history and both snapshots agree.
        query: Select[DecisionRow] = (
            select(DecisionRow)
            .join(RiskRow, RiskRow.decision_id == DecisionRow.id)
            .where(RiskRow.id == self.risk_id)
            .with_for_update(of=DecisionRow, read=not write)
            .execution_options(populate_existing=True)
        )
        row: DecisionRow | None = await self.queries.session.scalar(query)
        risk: RiskRow | None = await self.queries.session.get(
            RiskRow, self.risk_id, with_for_update=write, populate_existing=True
        )
        if row is None or risk is None:
            raise Missing("risk")
        basis: MitigationBasis = MitigationBasis(
            risk=read_stored_json(
                RiskView,
                risk.snapshot_json,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            ),
            decision=read_stored_json(
                DecisionResult,
                row.snapshot_json,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            ),
        )
        if (
            basis.risk.id != self.risk_id
            or basis.risk.decision_id != row.id
            or basis.decision.decision_id != row.id
            or basis.decision.risk_id != self.risk_id
            or (
                basis.decision.run_id,
                basis.decision.question_id,
                basis.decision.question_revision,
            )
            != (row.run_id, row.question_id, row.question_revision)
        ):
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        history: ScalarResult[MitigationReviewRow] = await self.queries.session.scalars(
            select(MitigationReviewRow)
            .where(MitigationReviewRow.risk_id == self.risk_id)
            .order_by(MitigationReviewRow.version)
        )
        return review_mitigation(
            basis,
            tuple(read_event(item) for item in history),
            current_question=await self._current_question(row, lock=write),
            can_write=self.queries.actor.can_write,
        ), risk

    async def get(self) -> MitigationReview:
        await self._origin()
        review: MitigationReview
        review, _ = await self._load()
        return review

    async def execute(self, command: MitigationCommand) -> MitigationEvent:
        self.queries.require_writer()
        run_id: UUID = await self._origin()
        digest: str = command_digest("mitigation", self.risk_id, command)
        await guard_operation_scope(
            self.queries.session,
            "mitigation",
            command.operation_id,
            select(MitigationReviewRow.operation_id).where(
                MitigationReviewRow.operation_id == command.operation_id,
                MitigationReviewRow.risk_id != self.risk_id,
            ),
        )
        previous: MitigationReviewRow | None = await self.queries.session.scalar(
            select(MitigationReviewRow).where(
                MitigationReviewRow.operation_id == command.operation_id
            )
        )
        if previous is not None:
            receipt: MitigationEvent = read_event(previous)
            if previous.digest != digest or receipt.author_id != self.queries.actor.id:
                raise ClarificationConflict("operation_payload_changed")
            return receipt

        # Like assumption replacement/verification, acquire the run before decision and risk.
        await self.queries.extraction(run_id, lock=True)
        review: MitigationReview
        risk: RiskRow
        review, risk = await self._load(write=True)
        event: MitigationEvent = mitigation_event(review, command, self.queries.actor)
        if event.result is not None:
            risk.snapshot_json = event.result.model_dump_json()
        self.queries.session.add(
            MitigationReviewRow(
                risk_id=self.risk_id,
                version=event.version,
                operation_id=command.operation_id,
                digest=digest,
                event_json=event.model_dump_json(),
            )
        )
        return event
