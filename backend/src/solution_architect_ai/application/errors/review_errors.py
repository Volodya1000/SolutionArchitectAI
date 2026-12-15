from solution_architect_ai.application.errors.chat_errors import DiscussionStateConflict
from solution_architect_ai.application.errors.structured_errors import (
    ContextSize,
    StructuredErrorCode,
)


class ReviewGenerationFailure(DiscussionStateConflict):
    def __init__(self, reason: StructuredErrorCode, context_size: ContextSize | None) -> None:
        super().__init__(f"review_{reason.value}")
        self.reason: StructuredErrorCode = reason
        self.context_size: ContextSize | None = context_size
