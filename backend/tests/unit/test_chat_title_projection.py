from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.models.inbound.chat_dto import ChatTitleState, ChatView
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.models import ChatRow
from solution_architect_ai.persistence.queries import chat_view

CHAT_ID: Final[UUID] = UUID("20000000-0000-4000-8000-000000000001")
TASK_ID: Final[UUID] = UUID("20000000-0000-4000-8000-000000000002")
CREATED_AT: Final[datetime] = datetime(2026, 12, 8, tzinfo=UTC)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (None, "manual"),
        (RunStatus.QUEUED, "pending"),
        (RunStatus.RUNNING, "running"),
        (RunStatus.COMPLETED, "completed"),
        (RunStatus.FAILED, "failed"),
    ],
)
def test_title_generation_status_preserves_the_http_contract(
    status: RunStatus | None, expected: ChatTitleState
) -> None:
    row: ChatRow = ChatRow(
        id=CHAT_ID,
        task_id=TASK_ID,
        title="План интеграции",
        pinned=True,
        title_generation_status=status,
        title_revision=7,
        state="open",
        state_revision=0,
        created_at=CREATED_AT,
    )

    view: ChatView = chat_view(row)

    assert view == ChatView(
        id=CHAT_ID,
        task_id=TASK_ID,
        title="План интеграции",
        pinned=True,
        title_state=expected,
        title_revision=7,
        created_at=CREATED_AT,
    )


@pytest.mark.parametrize("status", ["unknown", "manual", "pending", "waiting_input", "cancelled"])
def test_invalid_stored_title_generation_status_is_rejected(status: str) -> None:
    row: ChatRow = ChatRow(title_generation_status=status)

    with pytest.raises(StoredDataCorrupt):
        chat_view(row)
