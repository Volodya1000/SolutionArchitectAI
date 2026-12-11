import logging
from time import monotonic

from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.models.chat_title import (
    ChatTitle,
    TitlePolicy,
    title_context,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.chat_title import CHAT_TITLE_PROMPT
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.outbound.chat_title_models import TitleConversation
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.chat_title_protocols import ChatTitleStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.messages import MessageRole

logger: logging.Logger = logging.getLogger(__name__)


class ChatTitleWorkflow:
    def __init__(
        self,
        store_context: StoreContext[ChatTitleStore],
        generator: StructuredOutputGenerator,
        policy: TitlePolicy,
        capacity: CapacityGate,
    ) -> None:
        self.store_context: StoreContext[ChatTitleStore] = store_context
        self.generator: StructuredOutputGenerator = generator
        self.policy: TitlePolicy = policy
        self.capacity: CapacityGate = capacity

    async def execute_one(self) -> None:
        # Chat replies retain the shared model limit. Admission also defers titles while runs wait.
        async with self.capacity.hold():
            store: ChatTitleStore
            async with self.store_context.open() as store:
                conversation: TitleConversation | None = await store.claim_title()
            if conversation is None:
                return
            title: str | None = None
            try:
                response: ChatTitle = await self.generator.generate(
                    StructuredRequest(
                        (
                            StructuredMessage(MessageRole.SYSTEM, CHAT_TITLE_PROMPT),
                            StructuredMessage(MessageRole.USER, title_context(conversation)),
                        ),
                        self.policy.profile,
                    ),
                    ChatTitle,
                    ExecutionBudget(
                        max_total_requests=1,
                        deadline=monotonic() + self.policy.deadline_seconds,
                        request_timeout=self.policy.request_seconds,
                        network_retries=0,
                        correction_retries=0,
                    ),
                )
                title = response.title
            except StructuredGenerationFailure as error:
                logger.info(
                    "chat_title_unavailable chat_id=%s code=%s", conversation.chat_id, error.reason
                )
            async with self.store_context.open() as store:
                await store.finish_title(conversation.chat_id, title)
