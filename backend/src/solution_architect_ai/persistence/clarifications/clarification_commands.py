from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Select, and_, or_, select

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import (
    ClarificationConflict as Conflict,
)
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    check_answer_revision,
    check_resume,
    check_sources,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    ClarificationView,
    CommandResult,
    DecisionResult,
    ReplaceAssumption,
    ResolveAssumption,
    ResumeRun,
    RetainedRemainder,
    RiskView,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionStart,
    ExtractionView,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    SourceReviewVerdict,
)
from solution_architect_ai.domain.architecture.analysis import ResolutionAudit
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.assumption_commands import (
    replace_assumption,
    save_remainder,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    DecisionRow,
    QuestionLinkRow,
    QuestionRevisionRow,
    QuestionRow,
    RiskRow,
)
from solution_architect_ai.persistence.clarifications.clarification_queries import (
    ClarificationQueries,
)
from solution_architect_ai.persistence.clarifications.operation_log import ClarificationOperationLog
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.stored_data import read_stored_json


class ClarificationCommands:
    def __init__(self, clarification_queries: ClarificationQueries) -> None:
        self.clarification_queries: ClarificationQueries = clarification_queries
        self._operations: ClarificationOperationLog = ClarificationOperationLog(
            clarification_queries.session, clarification_queries.actor
        )

    async def review_mandatory_answer(
        self, run_id: UUID, decision: DecisionResult, verdict: SourceReviewVerdict
    ) -> None:
        await self.clarification_queries.extraction(run_id)
        decision_row: DecisionRow | None = await self.clarification_queries.session.get(
            DecisionRow, decision.decision_id
        )
        if decision_row is None:
            raise Missing("decision")
        extractions: list[ExtractionRow] = await self.lock_question_runs(
            decision_row.question_id, decision_row.question_revision, run_id
        )
        revision: QuestionRevisionRow = await self.clarification_queries.question(
            run_id, decision.question_id, lock=True
        )
        question: ClarificationQuestion = await self.clarification_queries.bound_question(
            run_id, decision.question_id
        )
        if (
            question.revision != decision.question_revision
            or question.status != "answered"
            or question.mandatory_conflict is None
            or question.mandatory_conflict_resolved
        ):
            return
        if not verdict.resolved:
            await self.reopen(decision, verdict.reason, extractions)
            return
        if decision.kind != "answer" or verdict.answer_decision_ids != [decision.decision_id]:
            raise Conflict("mandatory_correction_required")
        snapshot: ClarificationQuestion = read_stored_json(
            ClarificationQuestion,
            revision.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        snapshot.mandatory_conflict_resolved = True
        revision.snapshot_json = snapshot.model_dump_json()

    async def answer(
        self, run_id: UUID, question_id: UUID, command: AnswerClarification
    ) -> DecisionResult:
        await self.clarification_queries.extraction(run_id)
        operation_kind: str = f"answer:{run_id}"
        previous: str | None = await self._operations.replay(
            command.operation_id, operation_kind, question_id, command
        )
        if previous is not None:
            return read_stored_json(
                DecisionResult,
                previous,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
        extractions: list[ExtractionRow] = []
        if command.open_remainder is not None:
            extractions = await self.lock_question_runs(
                question_id, command.expected_question_revision, run_id
            )
        state: ClarificationRunRow = await self.clarification_queries.run(run_id, lock=True)
        revision: QuestionRevisionRow = await self.clarification_queries.question(
            run_id, question_id, lock=True
        )
        bound_question: ClarificationQuestion = await self.clarification_queries.bound_question(
            run_id, question_id
        )
        check_answer_revision(bound_question, command)
        extraction: ExtractionRow = await self.clarification_queries.extraction(run_id)
        if extraction.status in {RunStatus.CANCELLED, RunStatus.CANCELLING, RunStatus.FAILED}:
            raise Conflict("extraction_not_resumable")
        check_sources(bound_question, command.source_versions)
        if bound_question.status == "assumed":
            await self.replace_blocked_assumption(run_id, bound_question, extraction)
            revision = await self.clarification_queries.question(run_id, question_id, lock=True)
        question: ClarificationQuestion = read_stored_json(
            ClarificationQuestion,
            revision.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        residual_id: UUID | None = None
        if command.open_remainder is not None:
            residual_id = await save_remainder(
                self.clarification_queries,
                bound_question,
                command.open_remainder,
                run_id,
                command.operation_id,
                extractions,
            )
        decision: DecisionResult = DecisionResult(
            operation_id=command.operation_id,
            run_id=run_id,
            question_id=question_id,
            question_revision=revision.revision,
            decision_id=uuid4(),
            kind=command.kind,
            text=command.text,
            basis=command.basis,
            author_id=self.clarification_queries.actor.id,
            author=self.clarification_queries.actor.name,
            created_at=datetime.now(UTC),
            requirement_ids=tuple(bound_question.requirement_ids),
            source_versions=tuple(command.source_versions),
            assumption=command.assumption,
            scope=command.scope,
            residual_question_id=residual_id,
            risk_id=uuid4() if command.assumption is not None else None,
        )
        self.clarification_queries.session.add(
            DecisionRow(
                id=decision.decision_id,
                question_id=question_id,
                question_revision=revision.revision,
                run_id=run_id,
                snapshot_json=decision.model_dump_json(),
            )
        )
        await self.clarification_queries.session.flush()
        self.save_risk(decision)
        question.status = "assumed" if command.kind == "assumption" else "answered"
        revision.status, revision.snapshot_json = question.status, question.model_dump_json()
        state.resume_pending = True
        state.resume_version += 1
        related: ExtractionRow
        for related in extractions:
            if related.id != run_id:
                state = await self.clarification_queries.run(related.id, lock=True)
                state.resume_pending = True
                state.resume_version += 1
        self._operations.record(operation_kind, question_id, command, decision)
        return decision

    async def preflight_answer(
        self, run_id: UUID, question_id: UUID, command: AnswerClarification
    ) -> DecisionResult | None:
        extraction: ExtractionRow = await self.clarification_queries.extraction(run_id)
        previous: str | None = await self._operations.replay(
            command.operation_id, f"answer:{run_id}", question_id, command
        )
        if previous is not None:
            return read_stored_json(
                DecisionResult,
                previous,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
        question: ClarificationQuestion = await self.clarification_queries.bound_question(
            run_id, question_id
        )
        check_answer_revision(question, command)
        check_sources(question, command.source_versions)
        selected: ExtractionStart = read_stored_json(
            ExtractionStart,
            extraction.command_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        if not {source.version_id for source in command.source_versions} <= set(
            selected.version_ids
        ):
            raise Conflict("source_versions_changed")
        return None

    async def replace_blocked_assumption(
        self, run_id: UUID, question: ClarificationQuestion, extraction: ExtractionRow
    ) -> None:
        view: ClarificationView = await self.clarification_queries.get(run_id)
        decision: DecisionResult = next(
            item
            for item in view.decisions
            if item.question_id == question.id and item.question_revision == question.revision
        )
        await self.reopen(
            decision,
            f"Допущение не устраняет противоречие обязательному правилу. {question.mandatory_conflict}",
            [extraction],
        )

    async def preflight_resume(self, run_id: UUID, command: ResumeRun) -> CommandResult | None:
        await self.clarification_queries.extraction(run_id)
        previous: str | None = await self._operations.replay(
            command.operation_id, "resume", run_id, command
        )
        return (
            read_stored_json(
                CommandResult,
                previous,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
            if previous is not None
            else None
        )

    def save_risk(self, decision: DecisionResult) -> None:
        if decision.assumption is not None and decision.risk_id is not None:
            risk: RiskView = RiskView(
                id=decision.risk_id,
                decision_id=decision.decision_id,
                consequences=decision.assumption.consequences,
                mitigation=decision.assumption.mitigation,
            )
            self.clarification_queries.session.add(
                RiskRow(
                    id=risk.id,
                    decision_id=decision.decision_id,
                    snapshot_json=risk.model_dump_json(),
                )
            )

    async def resume(self, run_id: UUID, command: ResumeRun) -> CommandResult:
        await self.clarification_queries.extraction(run_id)
        previous: str | None = await self._operations.replay(
            command.operation_id, "resume", run_id, command
        )
        if previous is not None:
            return read_stored_json(
                CommandResult,
                previous,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
        state: ClarificationRunRow = await self.clarification_queries.run(run_id, lock=True)
        view: ClarificationView = await self.clarification_queries.get(run_id)
        check_resume(view, command)
        extraction: ExtractionRow = await self.clarification_queries.extraction(run_id)
        if extraction.status in {RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.CANCELLING}:
            raise Conflict("extraction_not_resumable")
        state.resume_pending = True
        state.resume_version += 1
        result: CommandResult = CommandResult(
            operation_id=command.operation_id, run_id=run_id, cycle=state.cycle
        )
        self._operations.record("resume", run_id, command, result)
        return result

    async def resolve(self, decision_id: UUID, command: ResolveAssumption) -> DecisionResult:
        decision_row: DecisionRow | None = await self.clarification_queries.session.get(
            DecisionRow, decision_id
        )
        if decision_row is None:
            raise Missing("assumption")
        await self.clarification_queries.extraction(decision_row.run_id)
        previous: str | None = await self._operations.replay(
            command.operation_id, "resolve", decision_id, command
        )
        if previous is not None:
            return read_stored_json(
                DecisionResult,
                previous,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
        extractions: list[ExtractionRow] = await self.lock_question_runs(
            decision_row.question_id, decision_row.question_revision, decision_row.run_id
        )
        await self.clarification_queries.run(decision_row.run_id, lock=True)
        await self.clarification_queries.session.refresh(decision_row, with_for_update=True)
        decision: DecisionResult = read_stored_json(
            DecisionResult,
            decision_row.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        if (
            decision.kind != "assumption"
            or decision.resolution != "pending"
            or decision.revision != command.expected_revision
        ):
            raise Conflict("stale_assumption_revision")
        decision = decision.resolve(
            "confirmed" if command.resolution == "confirm" else "rejected",
            ResolutionAudit(
                command.reason,
                self.clarification_queries.actor.id,
                self.clarification_queries.actor.name,
                datetime.now(UTC),
            ),
        )
        decision_row.snapshot_json = decision.model_dump_json()
        risk_row: RiskRow | None = await self.clarification_queries.session.scalar(
            select(RiskRow).where(RiskRow.decision_id == decision_id).with_for_update()
        )
        if risk_row is None:
            raise Missing("risk")
        risk: RiskView = read_stored_json(
            RiskView,
            risk_row.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        risk = decision.resolved_risk(risk)
        risk_row.snapshot_json = risk.model_dump_json()
        question: ClarificationQuestion = await self.clarification_queries.bound_question(
            decision.run_id, decision.question_id
        )
        if command.resolution == "reject" or question.mandatory_conflict is not None:
            await self.reopen(decision, command.reason, extractions)
        result: DecisionResult = decision.model_copy(update={"operation_id": command.operation_id})
        self._operations.record("resolve", decision_id, command, result)
        return result

    async def replace(self, decision_id: UUID, command: ReplaceAssumption) -> DecisionResult:
        row: DecisionRow | None = await self.clarification_queries.session.get(
            DecisionRow, decision_id
        )
        if row is None:
            raise Missing("assumption")
        await self.clarification_queries.extraction(row.run_id)
        previous: str | None = await self._operations.replay(
            command.operation_id, "replace", decision_id, command
        )
        if previous is not None:
            return read_stored_json(
                DecisionResult,
                previous,
                failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
            )
        related: tuple[tuple[UUID, int], ...] = (
            ((command.remainder.question_id, command.remainder.expected_revision),)
            if isinstance(command.remainder, RetainedRemainder)
            else ()
        )
        extractions: list[ExtractionRow] = await self.lock_question_runs(
            row.question_id, row.question_revision, row.run_id, related_revisions=related
        )
        await self.clarification_queries.run(row.run_id, lock=True)
        residual_id: UUID | None = None
        remainder_text: str | None = (
            command.remainder.text
            if command.remainder is not None and command.remainder.kind == "new"
            else command.open_remainder
        )
        if remainder_text is not None:
            question: ClarificationQuestion = await self.clarification_queries.bound_question(
                row.run_id, row.question_id
            )
            residual_id = await save_remainder(
                self.clarification_queries,
                question,
                remainder_text,
                row.run_id,
                command.operation_id,
                extractions,
            )
        result: DecisionResult = await replace_assumption(
            self.clarification_queries, decision_id, command, extractions, residual_id
        )
        extraction: ExtractionRow
        for extraction in extractions:
            state: ClarificationRunRow = await self.clarification_queries.run(
                extraction.id, lock=True
            )
            state.resume_pending = True
            state.resume_version += 1
        return result

    async def lock_question_runs(
        self,
        question_id: UUID,
        revision: int,
        run_id: UUID,
        *,
        require_resumable: bool = True,
        related_revisions: tuple[tuple[UUID, int], ...] = (),
    ) -> list[ExtractionRow]:
        linked: Select[UUID] = select(QuestionLinkRow.run_id).where(
            or_(
                *(
                    and_(
                        QuestionLinkRow.question_id == identity, QuestionLinkRow.revision == version
                    )
                    for identity, version in ((question_id, revision), *related_revisions)
                )
            )
        )
        # Lock every affected run before taking state/decision/question locks. An answer
        # can hold its own run while waiting for the shared question revision.
        query: Select[ExtractionRow] = (
            select(ExtractionRow)
            .where(
                ExtractionRow.task_id == self.clarification_queries.actor.task_id,
                or_(
                    ExtractionRow.id == run_id,
                    and_(
                        ExtractionRow.id.in_(linked),
                        ExtractionRow.status.not_in(
                            (RunStatus.CANCELLED, RunStatus.CANCELLING, RunStatus.FAILED)
                        ),
                    ),
                ),
            )
            .order_by(ExtractionRow.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        extractions: list[ExtractionRow] = list(
            await self.clarification_queries.session.scalars(query)
        )
        processed: ExtractionRow = next(row for row in extractions if row.id == run_id)
        if require_resumable and processed.status in {
            RunStatus.CANCELLED,
            RunStatus.CANCELLING,
            RunStatus.FAILED,
        }:
            raise Conflict("extraction_not_resumable")
        return extractions

    async def reopen(
        self, decision: DecisionResult, reason: str, extractions: list[ExtractionRow]
    ) -> None:
        identity: QuestionRow | None = await self.clarification_queries.session.get(
            QuestionRow, decision.question_id, with_for_update=True
        )
        old: QuestionRevisionRow = await self.clarification_queries.question(
            decision.run_id, decision.question_id, lock=True
        )
        if old.revision != decision.question_revision:
            return
        if identity is None:
            raise Missing("question")
        question: ClarificationQuestion = read_stored_json(
            ClarificationQuestion,
            old.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        question.previous_basis, question.basis = question.basis, reason
        question.revision, question.status = identity.revision + 1, "open"
        question.mandatory_conflict_resolved = False
        identity.revision = question.revision
        self.clarification_queries.session.add(
            QuestionRevisionRow(
                question_id=question.id,
                revision=question.revision,
                status="open",
                snapshot_json=question.model_dump_json(),
            )
        )
        extraction: ExtractionRow
        for extraction in extractions:
            await self._reopen_linked_run(extraction, question, decision.question_revision)

    async def _reopen_linked_run(
        self, extraction: ExtractionRow, question: ClarificationQuestion, expected_revision: int
    ) -> None:
        link: QuestionLinkRow | None = await self.clarification_queries.session.get(
            QuestionLinkRow, (extraction.id, question.id)
        )
        if link is None:
            raise Missing("question_link")
        if link.revision != expected_revision:
            return
        state: ClarificationRunRow = await self.clarification_queries.run(extraction.id, lock=True)
        link.revision = question.revision
        state.cycle += 1
        state.resume_pending = True
        state.resume_version += 1
        view: ExtractionView = read_stored_json(
            ExtractionView,
            extraction.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        view.status = RunStatus.WAITING_INPUT
        extraction.status, extraction.snapshot_json = view.status.value, view.model_dump_json()
