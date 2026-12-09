from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import (
    Conflict,
    DiscussionStateConflict,
    StoredDataCorrupt,
)
from solution_architect_ai.application.models.inbound.chat_dto import (
    ChangeDiscussionState,
    DiscussionStateView,
)
from solution_architect_ai.domain.discussions import (
    DiscussionConflict,
    DiscussionState,
    discussion_revision,
)
from solution_architect_ai.domain.runs import ACTIVE_STATUSES
from solution_architect_ai.persistence.models import ChatRow, DiscussionStateOperationRow, RunRow
from solution_architect_ai.persistence.operation_scope import guard_operation_scope
from solution_architect_ai.persistence.stored_data import read_stored_json


async def change_discussion_state(
    session: AsyncSession, chat: ChatRow, command: ChangeDiscussionState
) -> DiscussionStateView:
    # The caller holds the same chat lock used by run creation.
    try:
        await guard_operation_scope(
            session,
            "discussion-state",
            command.operation_id,
            select(DiscussionStateOperationRow.operation_id).where(
                DiscussionStateOperationRow.operation_id == command.operation_id,
                DiscussionStateOperationRow.chat_id != chat.id,
            ),
        )
    except Conflict as error:
        raise DiscussionStateConflict(error.code) from error
    receipt: DiscussionStateOperationRow | None = await session.get(
        DiscussionStateOperationRow, command.operation_id
    )
    if receipt is not None:
        saved: ChangeDiscussionState = read_stored_json(
            ChangeDiscussionState,
            receipt.command_json,
            failure=StoredDataCorrupt("stored_data_corrupt"),
        )
        if saved != command:
            raise DiscussionStateConflict("operation_payload_changed")
        return read_stored_json(
            DiscussionStateView,
            receipt.result_json,
            failure=StoredDataCorrupt("stored_data_corrupt"),
        )
    active: bool = bool(
        await session.scalar(
            select(
                select(RunRow.id)
                .where(RunRow.chat_id == chat.id, RunRow.status.in_(ACTIVE_STATUSES))
                .exists()
            )
        )
    )
    try:
        revision: int = discussion_revision(
            DiscussionState(chat.state),
            command.state,
            chat.state_revision,
            command.expected_revision,
            active=active,
        )
    except DiscussionConflict as error:
        raise DiscussionStateConflict(error.reason) from error
    result: DiscussionStateView = DiscussionStateView(
        chat_id=chat.id, state=command.state, state_revision=revision
    )
    chat.state = command.state.value
    chat.state_revision = revision
    session.add(
        DiscussionStateOperationRow(
            operation_id=command.operation_id,
            chat_id=chat.id,
            command_json=command.model_dump_json(),
            result_json=result.model_dump_json(),
        )
    )
    await session.flush()
    return result
