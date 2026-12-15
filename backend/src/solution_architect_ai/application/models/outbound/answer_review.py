from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.models.inbound.answer_review import AnswerEvent, AnswerReview
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


@dataclass(frozen=True)
class ReviewContext:
    chat_id: UUID
    pinned: ClarificationView
    sources: list[SourceRef]
    current: bool
    messages: list[MessageView]
    events: tuple[AnswerEvent, ...]

    def view(self) -> AnswerReview:
        return AnswerReview(
            chat_id=self.chat_id,
            events=self.events,
            current_basis=self.current,
            last_message_id=self.messages[-1].id if self.messages else None,
        )
