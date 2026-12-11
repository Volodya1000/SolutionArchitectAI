import json
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.context.source_fingerprints import (
    has_changed_clarification_basis,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    SourceRef,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    QuestionLinkRow,
    QuestionRevisionRow,
    QuestionRow,
)
from solution_architect_ai.persistence.stored_data import (
    read_stored_json,
)


async def read_question_revision(
    session: AsyncSession, question_id: UUID, revision: int
) -> QuestionRevisionRow:
    row: QuestionRevisionRow | None = await session.get(
        QuestionRevisionRow, (question_id, revision)
    )
    if row is None:
        raise Missing("question_revision")
    return row


async def revise_question(
    session: AsyncSession, identity: QuestionRow, question: ClarificationQuestion
) -> None:
    previous: QuestionRevisionRow | None = await session.get(
        QuestionRevisionRow, (identity.id, identity.revision)
    )
    if previous is None:
        raise Missing("question_revision")
    old: ClarificationQuestion = read_stored_json(
        ClarificationQuestion,
        previous.snapshot_json,
        failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
    )
    if question.previous_basis != old.basis:
        return
    if not has_changed_clarification_basis(old, question):
        return
    identity.revision += 1
    question.id, question.revision, question.status = identity.id, identity.revision, "open"
    session.add(
        QuestionRevisionRow(
            question_id=identity.id,
            revision=identity.revision,
            status="open",
            snapshot_json=question.model_dump_json(),
        )
    )


async def persist_question(
    session: AsyncSession,
    task_id: UUID,
    state: ClarificationRunRow,
    question: ClarificationQuestion,
) -> None:
    identity: QuestionRow | None = await session.scalar(
        select(QuestionRow)
        .where(
            QuestionRow.task_id == task_id,
            QuestionRow.history_id == state.history_id,
            QuestionRow.gap_key == question.gap_key,
        )
        .with_for_update()
    )
    if identity is None:
        identity = QuestionRow(
            id=question.id,
            task_id=task_id,
            history_id=state.history_id,
            gap_key=question.gap_key,
            revision=1,
        )
        session.add(identity)
        await session.flush()
        session.add(
            QuestionRevisionRow(
                question_id=identity.id,
                revision=1,
                status="open",
                snapshot_json=question.model_dump_json(),
            )
        )
    else:
        current_revision: QuestionRevisionRow = await read_question_revision(
            session, identity.id, identity.revision
        )
        current_question: ClarificationQuestion = read_stored_json(
            ClarificationQuestion,
            current_revision.snapshot_json,
            failure=StoredExtractionCorrupt("stored_extraction_corrupt"),
        )
        if has_changed_clarification_basis(current_question, question):
            question.previous_basis = current_question.basis
            question.previous_sources = current_question.sources
            await revise_question(session, identity, question)
    link: QuestionLinkRow | None = await session.get(QuestionLinkRow, (state.run_id, identity.id))
    if link is None:
        session.add(
            QuestionLinkRow(
                run_id=state.run_id,
                question_id=identity.id,
                revision=identity.revision,
                requirement_ids_json=json.dumps(
                    [str(identifier) for identifier in question.requirement_ids]
                ),
                sources_json=TypeAdapter(list[SourceRef]).dump_json(question.sources).decode(),
            )
        )
    await session.flush()
