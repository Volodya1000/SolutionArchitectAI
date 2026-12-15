from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.answer_review import AnswerAction, AnswerEvent
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    DecisionResult,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext


class AnswerReviewStore(Protocol):
    async def replay(self, chat_id: UUID, command: AnswerAction) -> AnswerEvent | None: ...
    async def context(self, chat_id: UUID, *, lock: bool = False) -> ReviewContext: ...
    async def answer(
        self, run_id: UUID, question_id: UUID, command: AnswerClarification
    ) -> DecisionResult: ...
    def append(self, chat_id: UUID, command: AnswerAction, event: AnswerEvent) -> None: ...
