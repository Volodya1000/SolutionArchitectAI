from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.domain.discussions import DiscussionState
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.runs import RunErrorCode, RunStatus

type Theme = Literal["light", "dark", "system"]

# Preserve the HTTP vocabulary independently of the domain run lifecycle.
type ChatTitleState = Annotated[
    Literal["pending", "running", "completed", "failed", "manual"], Field(title="ChatTitleState")
]


def database_text(value: str) -> str:
    if "\0" in value:
        raise ValueError("Text must not contain U+0000")
    return value


type Text = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=16000),
    AfterValidator(database_text),
]


type ChatTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(database_text),
]


class ChatCreate(DTO):
    title: ChatTitle | None = None


class ChatUpdate(DTO):
    title: ChatTitle | None = None
    pinned: bool | None = None


class ChangeDiscussionState(DTO):
    operation_id: UUID
    state: DiscussionState
    expected_revision: int = Field(ge=0)


class DiscussionStateView(DTO):
    chat_id: UUID
    state: DiscussionState
    state_revision: int = Field(ge=0)


class StartRun(DTO):
    command_id: UUID
    content: Text


class ChatQuestionPreview(DTO):
    text: str = Field(max_length=161)
    asked_at: datetime


class ChatView(DTO):
    id: UUID
    task_id: UUID
    title: str
    pinned: bool = False
    discussion_kind: (
        Literal["question", "assumption", "requirement", "source", "decision", "model_data"] | None
    ) = None
    title_state: ChatTitleState = "manual"
    title_revision: int = 0
    state: DiscussionState = DiscussionState.OPEN
    state_revision: int = Field(default=0, ge=0)
    created_at: datetime
    last_question: ChatQuestionPreview | None = Field(default=None, exclude_if=lambda v: v is None)


class MessageView(DTO):
    id: UUID
    role: MessageRole
    content: str
    position: int
    incomplete: bool


class RunView(DTO):
    id: UUID
    chat_id: UUID
    assistant_message_id: UUID
    status: RunStatus
    sequence: int
    content: str
    incomplete: bool

    error_code: RunErrorCode | str | None
    model: str
    source_check: bool = False
    config_digest: str
    created_at: datetime


class RunSnapshotEvent(DTO):
    run_id: UUID
    sequence: int
    kind: Literal["snapshot"] = "snapshot"
    payload: RunView


class ChatTitleEvent(DTO):
    run_id: UUID
    kind: Literal["chat_title"] = "chat_title"
    payload: ChatView
    final: bool


class ChatSnapshot(DTO):
    chat: ChatView
    messages: list[MessageView]
    runs: list[RunView]


class Preferences(DTO):
    theme: Theme = "system"


class ModelStatus(DTO):
    model: str
    available: bool
