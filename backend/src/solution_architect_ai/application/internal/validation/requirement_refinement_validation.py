from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import DiscussionStateConflict
from solution_architect_ai.application.errors.requirement_refinement_errors import (
    RefinementConflictCode,
)
from solution_architect_ai.application.internal.models.answer_review_models import (
    UNSUPPORTED_REVIEW_INTENTS,
)
from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementCandidate,
)
from solution_architect_ai.application.internal.validation.answer_review_validation import (
    exact_user_quote,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementContent,
)
from solution_architect_ai.domain.messages import MessageRole


def validate_refinement_support(
    candidate: RefinementCandidate, conversation: list[MessageView]
) -> RefinementContent:
    messages: dict[UUID, MessageView] = {message.id: message for message in conversation}
    latest: MessageView | None = next(
        (message for message in reversed(conversation) if message.role == MessageRole.USER),
        None,
    )
    if (
        candidate.intent in UNSUPPORTED_REVIEW_INTENTS
        or not candidate.references
        or latest is None
        or not any(reference.message_id == latest.id for reference in candidate.references)
        or any(not exact_user_quote(reference, messages) for reference in candidate.references)
    ):
        raise DiscussionStateConflict(RefinementConflictCode.SUPPORT_MISSING)
    return candidate.content
