from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.chat.chat_generation import (
    ChatGenerationWorkflow,
)
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.internal.workflows.transactions import (
    DirectTransactionRunner,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import (
    LLM,
    ChatStore,
    TokenCounter,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker


def chat_worker(
    chat_store_context: StoreContext[ChatStore],
    llm: LLM,
    policy: GenerationPolicy,
    counter: TokenCounter,
    discussion_context: DiscussionContext | None = None,
) -> RunWorker:
    capacity: GenerationCapacity = GenerationCapacity(policy.concurrency)
    return RunWorker(
        ChatGenerationWorkflow(
            chat_store_context,
            llm,
            policy,
            counter,
            GenerationRuntime(
                capacity,
                AsyncioTechnicalExecution(),
                TenacityRetryExecutor(),
                DirectTransactionRunner(),
            ),
            discussion_context=discussion_context,
        ),
        capacity,
    )
