from uuid import UUID

from solution_architect_ai.application.internal.context.discussion.discussion_scope import (
    select_discussion_scope,
)
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.outbound.discussion_models import DiscussionBinding
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService


async def get_discussion_binding(
    context: StoreContext[DiscussionStore], chat_id: UUID
) -> DiscussionBinding | None:
    store: DiscussionStore
    async with context.open() as store:
        return await store.get(chat_id)


async def get_discussion_clarifications(
    clarifications: ClarificationService, binding: DiscussionBinding
) -> ClarificationView | None:
    if binding.pinned is not None:
        return binding.pinned
    if binding.view.analysis_id is None:
        return None
    state: ClarificationView = await clarifications.get(binding.view.analysis_id)
    return select_discussion_scope(binding, state)
