import logging
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime
from functools import partial
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import (
    GenerationFailure,
    StorageUnavailable,
    StoredDataCorrupt,
)
from solution_architect_ai.application.errors.transaction_errors import TransactionRetriesExhausted
from solution_architect_ai.application.internal.context.chat.chat_context_builder import (
    generation_messages,
    select_context,
)
from solution_architect_ai.application.internal.context.discussion.decision_memory_context import (
    fit_memory,
)
from solution_architect_ai.application.internal.context.discussion.discussion_citations import (
    DiscussionCitationStream,
)
from solution_architect_ai.application.internal.context.discussion.requirement_lookup import (
    lookup_notice,
)
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatSnapshot,
    MessageView,
    RunView,
)
from solution_architect_ai.application.models.outbound.chat_models import Chunk, PendingRun
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.chat_protocols import (
    LLM,
    ChatStore,
    TokenCounter,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
)
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    ExecutionCancelled,
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetryExecutor
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.transaction_protocols import (
    TransactionRunner,
)
from solution_architect_ai.domain.runs import RunErrorCode, RunStatus

logger: logging.Logger = logging.getLogger(__name__)


class ChatGenerationWorkflow:
    def __init__(
        self,
        chat_store_context: StoreContext[ChatStore],
        llm: LLM,
        generation_policy: GenerationPolicy,
        chat_token_counter: TokenCounter,
        runtime: GenerationRuntime,
        *,
        discussion_context: DiscussionContext | None = None,
    ) -> None:
        self.chat_store_context: StoreContext[ChatStore] = chat_store_context
        self.llm: LLM = llm
        self.generation_policy: GenerationPolicy = generation_policy
        self.chat_token_counter: TokenCounter = chat_token_counter
        self.capacity: CapacityGate = runtime.capacity
        self.execution: TechnicalExecution = runtime.execution
        self.retry_executor: RetryExecutor = runtime.retries
        self.discussion_context: DiscussionContext | None = discussion_context
        self.transaction_runner: TransactionRunner = runtime.transactions

    async def recover(self) -> None:
        await self.transaction_runner.run(self.recover_transaction)

    async def recover_transaction(self) -> None:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            run: PendingRun
            for run in await store.queries.pending():
                await store.set_status(run.id, RunStatus.FAILED, RunErrorCode.PROCESS_INTERRUPTED)

    async def pending(self) -> list[PendingRun]:
        return await self.transaction_runner.run(self.pending_transaction)

    async def pending_transaction(self) -> list[PendingRun]:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.queries.pending()

    async def recover_run(self, run: PendingRun) -> bool:
        if run.status == RunStatus.CANCELLING:
            await self.finish(run.id, RunStatus.CANCELLED)
            return False
        if run.status == RunStatus.RUNNING:
            await self.finish(run.id, RunStatus.FAILED, RunErrorCode.PROCESSING_INTERRUPTED)
            return False
        return True

    async def finish(
        self, run_id: UUID, status: RunStatus, error: RunErrorCode | None = None
    ) -> None:
        run: RunView = await self.transaction_runner.run(
            partial(self.finish_transaction, run_id, status, error)
        )
        logger.info(
            "run_status run_id=%s chat_id=%s model=%s status=%s sequence=%s error_code=%s config_digest=%s output_characters=%s",
            run.id,
            run.chat_id,
            run.model,
            run.status,
            run.sequence,
            run.error_code,
            run.config_digest,
            len(run.content),
        )

    async def finish_transaction(
        self, run_id: UUID, status: RunStatus, error: RunErrorCode | None
    ) -> RunView:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            return await store.set_status(run_id, status, error)

    async def execute(self, run: PendingRun) -> None:
        run_id: UUID = run.id
        try:
            elapsed: float = (datetime.now(UTC) - run.created_at).total_seconds()
            await self.execution.run(
                partial(self.generate_with_capacity, run_id),
                timeout=max(0, self.generation_policy.deadline - elapsed),
            )
        except GenerationFailure as error:
            await self.safe_finish(run_id, RunStatus.FAILED, error.code)
        except TimeoutError:
            await self.safe_finish(run_id, RunStatus.FAILED, RunErrorCode.DEADLINE_EXCEEDED)
        except StoredDataCorrupt:
            await self.safe_finish(run_id, RunStatus.FAILED, RunErrorCode.STORED_DATA_CORRUPT)
        except TransactionRetriesExhausted:
            await self.safe_finish(run_id, RunStatus.FAILED, RunErrorCode.TRANSACTION_CONFLICT)
        except StorageUnavailable:
            logger.warning("run_database_unavailable run_id=%s", run_id)

    async def generate_with_capacity(self, run_id: UUID) -> None:
        async with self.capacity.hold():
            await self.generate(run_id)

    async def cancel(self, run_id: UUID, *, interrupted: bool) -> None:
        if interrupted:
            await self.safe_finish(run_id, RunStatus.FAILED, RunErrorCode.PROCESS_INTERRUPTED)
        else:
            await self.safe_finish(run_id, RunStatus.CANCELLED, None)

    async def safe_finish(
        self, run_id: UUID, status: RunStatus, error: RunErrorCode | None
    ) -> None:
        try:
            await self.finish(run_id, status, error)
        except (StorageUnavailable, TransactionRetriesExhausted):
            logger.warning("run_status_pending run_id=%s", run_id)

    async def claim(self, run_id: UUID) -> ChatSnapshot | None:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            run: RunView = await store.queries.get_run(run_id)
            if run.status != RunStatus.QUEUED:
                return None
            claimed: RunView = await store.set_status(run_id, RunStatus.RUNNING)
            if claimed.status != RunStatus.RUNNING:
                return None
            return await store.queries.snapshot(run.chat_id)

    async def generate(self, run_id: UUID) -> None:
        snapshot: ChatSnapshot | None = await self.transaction_runner.run(
            partial(self.claim, run_id)
        )
        if snapshot is None:
            return
        discussion: PreparedDiscussion | None = (
            await self.discussion_context.prepare(snapshot.chat.id)
            if self.discussion_context is not None
            else None
        )
        history: list[MessageView] = generation_messages(snapshot)
        if discussion is not None:
            discussion = fit_memory(
                discussion, history, self.generation_policy.input_budget, self.chat_token_counter
            )
        prefix: list[MessageView] = discussion.messages if discussion is not None else []
        messages: list[MessageView] = await self.execution.run_sync(
            partial(
                select_context,
                discussion.model_history(history) if discussion is not None else history,
                self.generation_policy.input_budget,
                self.chat_token_counter,
                prefix,
            )
        )
        notice: str | None = lookup_notice(messages[-1].content, discussion)
        if notice is not None:
            await self.flush(run_id, notice, source_check=True)
            await self.finish(run_id, RunStatus.COMPLETED)
            return
        await self.retry_executor.run(
            partial(
                self.consume,
                run_id,
                messages,
                discussion.references if discussion is not None else None,
                discussion.requirement_codes if discussion is not None else {},
            ),
            self.generation_policy.retry_settings(),
            partial(self.can_retry, run_id),
        )
        await self.finish(run_id, RunStatus.COMPLETED)

    async def can_retry(self, run_id: UUID, error: BaseException) -> bool:
        if not isinstance(error, GenerationFailure) or not error.retryable:
            return False
        store: ChatStore
        async with self.chat_store_context.open() as store:
            current: RunView = await store.queries.get_run(run_id)
        return not current.content

    async def consume(
        self,
        run_id: UUID,
        messages: list[MessageView],
        references: Mapping[str, str] | None = None,
        requirement_codes: Mapping[str, str] | None = None,
    ) -> None:
        finish: str | None = None
        has_text: bool = False
        citations: DiscussionCitationStream = DiscussionCitationStream(
            references, requirement_codes=requirement_codes or {}
        )
        chunks: AsyncIterator[Chunk]
        async with self.llm.stream(messages) as chunks:
            chunk: Chunk
            async for chunk in chunks:
                has_text = has_text or bool(chunk.text.strip())
                finish = chunk.finish or finish
                text: str = citations.feed(chunk.text)
                if text:
                    await self.flush(run_id, text)
        remaining: str = citations.feed("", final=True)
        if remaining:
            await self.flush(run_id, remaining)
        if not has_text:
            raise GenerationFailure(RunErrorCode.EMPTY_RESPONSE)
        if finish != "stop":
            raise GenerationFailure(RunErrorCode.INCOMPLETE_RESPONSE)

    async def flush(self, run_id: UUID, text: str, *, source_check: bool = False) -> None:
        await self.transaction_runner.run(
            partial(self.append_transaction, run_id, text, source_check=source_check)
        )

    async def append_transaction(self, run_id: UUID, text: str, *, source_check: bool) -> None:
        store: ChatStore
        async with self.chat_store_context.open() as store:
            if not await store.append(run_id, text, source_check=source_check):
                raise ExecutionCancelled
