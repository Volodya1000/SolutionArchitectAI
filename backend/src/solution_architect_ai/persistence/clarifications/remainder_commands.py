from uuid import UUID

from sqlalchemy import select

from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
    RetainedRemainder,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    QuestionLinkRow,
    QuestionRevisionRow,
    QuestionRow,
)
from solution_architect_ai.persistence.clarifications.clarification_queries import (
    ClarificationQueries,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.stored_data import read_stored_json


async def retain_remainder(
    queries: ClarificationQueries,
    decision: DecisionResult,
    command: RetainedRemainder,
    extractions: list[ExtractionRow],
) -> UUID:
    references: set[UUID | None] = {
        decision.residual_question_id,
        *(r.residual_question_id for r in decision.previous_revisions),
    }
    state: ClarificationRunRow = await queries.run(decision.run_id)
    identity: QuestionRow | None = await queries.session.scalar(
        select(QuestionRow)
        .where(QuestionRow.id == command.question_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        identity is None
        or identity.task_id != queries.actor.task_id
        or identity.history_id != state.history_id
        or identity.id not in references
        or identity.revision != command.expected_revision
    ):
        raise ClarificationConflict("stale_question_revision")
    revision: QuestionRevisionRow = await queries.question(decision.run_id, identity.id, lock=True)
    question: ClarificationQuestion = read_stored_json(
        ClarificationQuestion,
        revision.snapshot_json,
        failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
    )
    if (
        revision.revision != command.expected_revision
        or revision.status != "open"
        or question.status != "open"
        or question.parent_question_id != decision.question_id
    ):
        raise ClarificationConflict("stale_question_revision")
    if question.text == command.text:
        return identity.id
    # Append a revision; old links, review snapshots and evidence remain historical facts.
    question = ClarificationQuestion.model_validate(
        question.model_dump() | {"text": command.text, "revision": identity.revision + 1}
    )
    identity.revision = question.revision
    queries.session.add(
        QuestionRevisionRow(
            question_id=identity.id,
            revision=question.revision,
            status="open",
            snapshot_json=question.model_dump_json(),
        )
    )
    for extraction in extractions:
        link: QuestionLinkRow | None = await queries.session.get(
            QuestionLinkRow, (extraction.id, identity.id)
        )
        if link is not None and link.revision == command.expected_revision:
            link.revision = question.revision
    return identity.id
