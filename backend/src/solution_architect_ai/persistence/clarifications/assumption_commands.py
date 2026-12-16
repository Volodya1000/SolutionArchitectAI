from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    AssumptionRevision,
    ClarificationQuestion,
    DecisionResult,
    ReplaceAssumption,
    RetainedRemainder,
    RiskView,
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
from solution_architect_ai.persistence.clarifications.remainder_commands import retain_remainder
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.stored_data import read_stored_json


async def save_remainder(
    queries: ClarificationQueries,
    question: ClarificationQuestion,
    text: str,
    origin_run: UUID,
    operation_id: UUID,
    extractions: list[ExtractionRow],
) -> UUID:
    remainder: ClarificationQuestion = ClarificationQuestion.model_validate(
        question.model_dump()
        | {
            "id": uuid4(),
            "gap_key": f"remainder:{question.id}:{operation_id}",
            "revision": 1,
            "text": text,
            "status": "open",
            "parent_question_id": question.id,
            "mandatory_conflict_resolved": False,
        }
    )
    state: ClarificationRunRow = await queries.run(origin_run)
    queries.session.add(
        QuestionRow(
            id=remainder.id,
            task_id=queries.actor.task_id,
            history_id=state.history_id,
            gap_key=remainder.gap_key,
            revision=1,
        )
    )
    await queries.session.flush()
    queries.session.add(
        QuestionRevisionRow(
            question_id=remainder.id,
            revision=1,
            status="open",
            snapshot_json=remainder.model_dump_json(),
        )
    )
    extraction: ExtractionRow
    for extraction in extractions:
        link: QuestionLinkRow | None = await queries.session.get(
            QuestionLinkRow, (extraction.id, question.id)
        )
        if link is None or link.revision != question.revision:
            continue
        queries.session.add(
            QuestionLinkRow(
                run_id=extraction.id,
                question_id=remainder.id,
                revision=1,
                requirement_ids_json=link.requirement_ids_json,
                sources_json=link.sources_json,
            )
        )
    return remainder.id


async def replace_assumption(
    queries: ClarificationQueries,
    decision_id: UUID,
    command: ReplaceAssumption,
    extractions: list[ExtractionRow],
    residual_id: UUID | None = None,
) -> DecisionResult:
    operations: ClarificationOperationLog = ClarificationOperationLog(
        queries.session, queries.actor
    )
    previous: str | None = await operations.replay(
        command.operation_id, "replace", decision_id, command
    )
    if previous is not None:
        return read_stored_json(
            DecisionResult, previous, failure=StoredExtractionCorrupt("stored_extraction_corrupt")
        )
    row: DecisionRow | None = await queries.session.get(
        DecisionRow, decision_id, with_for_update=True
    )
    if row is None:
        raise Missing("assumption")
    await queries.extraction(row.run_id)
    await queries.session.refresh(row, with_for_update=True)
    decision: DecisionResult = read_stored_json(
        DecisionResult,
        row.snapshot_json,
        failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
    )
    question: ClarificationQuestion = await queries.bound_question(row.run_id, row.question_id)
    details: AssumptionDetails = require_revisable(decision, question, command)
    risk_row: RiskRow | None = await queries.session.scalar(
        select(RiskRow).where(RiskRow.decision_id == decision_id).with_for_update()
    )
    if risk_row is None:
        raise Missing("risk")
    risk: RiskView = read_stored_json(
        RiskView,
        risk_row.snapshot_json,
        failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
    )
    if risk.status != "open":
        raise ClarificationConflict("stale_assumption_revision")
    if isinstance(command.remainder, RetainedRemainder):
        residual_id = await retain_remainder(queries, decision, command.remainder, extractions)
    old: AssumptionRevision = AssumptionRevision(
        revision=decision.revision,
        text=decision.text,
        basis=decision.basis,
        assumption=details,
        scope=decision.scope,
        author_id=decision.revision_author_id or decision.author_id,
        author=decision.revision_author or decision.author,
        created_at=decision.revised_at or decision.created_at,
        reason=decision.revision_reason,
        residual_question_id=decision.residual_question_id,
    )
    decision = decision.model_copy(
        update={
            "text": command.text,
            "basis": command.basis,
            "assumption": command.assumption,
            "scope": command.scope,
            "revision": decision.revision + 1,
            "previous_revisions": (*decision.previous_revisions, old),
            "revision_author_id": queries.actor.id,
            "revision_author": queries.actor.name,
            "revised_at": datetime.now(UTC),
            "revision_reason": command.reason,
            "residual_question_id": residual_id or decision.residual_question_id,
        }
    )
    row.snapshot_json = decision.model_dump_json()
    risk_row.snapshot_json = risk.model_copy(
        update={
            "consequences": command.assumption.consequences,
            "revision": risk.revision + 1,
            "mitigation": command.assumption.mitigation,
        }
    ).model_dump_json()
    result: DecisionResult = decision.model_copy(update={"operation_id": command.operation_id})
    operations.record("replace", decision_id, command, result)
    return result


def require_revisable(
    decision: DecisionResult, question: ClarificationQuestion, command: ReplaceAssumption
) -> AssumptionDetails:
    if (
        decision.kind != "assumption"
        or decision.resolution != "pending"
        or decision.revision != command.expected_revision
        or question.revision != decision.question_revision
        or question.status != "assumed"
    ):
        raise ClarificationConflict("stale_assumption_revision")
    if decision.assumption is None:
        raise Missing("assumption")
    return decision.assumption
