import logging
from functools import partial
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import (
    Conflict,
    Missing,
    StorageUnavailable,
)
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.errors.extraction_errors import (
    ExtractionError,
    StoredExtractionCorrupt,
)
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.errors.transaction_errors import TransactionRetriesExhausted
from solution_architect_ai.application.internal.workflows.extraction.failure_mapping import (
    extraction_failure_code,
)
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.protocols.outbound.capacity_protocols import (
    CapacityGate,
    HeartbeatScheduler,
)
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionGraph,
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.transaction_protocols import (
    TransactionRunner,
)
from solution_architect_ai.domain.runs import RunStatus

logger: logging.Logger = logging.getLogger(__name__)


class ExtractionExecutionWorkflow:
    def __init__(
        self,
        extraction_store_context: StoreContext[ExtractionStore],
        extraction_graph: ExtractionGraph,
        runtime: GenerationRuntime,
        deadline: float,
        *,
        heartbeat_scheduler: HeartbeatScheduler,
        clarification_store_context: StoreContext[ClarificationStore] | None = None,
    ) -> None:
        self.extraction_store_context: StoreContext[ExtractionStore] = extraction_store_context
        self.extraction_graph: ExtractionGraph = extraction_graph
        self.capacity: CapacityGate = runtime.capacity
        self.execution: TechnicalExecution = runtime.execution
        self.heartbeat_scheduler: HeartbeatScheduler = heartbeat_scheduler
        self.deadline: float = deadline
        self.clarification_store_context: StoreContext[ClarificationStore] | None = (
            clarification_store_context
        )
        self.transaction_runner: TransactionRunner = runtime.transactions

    async def finish(
        self, run_id: UUID, status: RunStatus, error: str | None = None
    ) -> RunStatus | None:
        try:
            return await self.transaction_runner.run(
                partial(self.finish_transaction, run_id, status, error)
            )
        except (StorageUnavailable, StoredExtractionCorrupt, TransactionRetriesExhausted):
            logger.warning("extraction_status_pending run_id=%s", run_id)
            return None

    async def finish_transaction(
        self, run_id: UUID, status: RunStatus, error: str | None
    ) -> RunStatus:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return (await store.set_status(run_id, status, error)).status

    async def execute(self, run_id: UUID) -> None:
        resume_version: int | None = None
        try:
            status: RunStatus | None = await self.finish(run_id, RunStatus.RUNNING)
            if status not in {RunStatus.RUNNING, RunStatus.WAITING_INPUT, RunStatus.COMPLETED}:
                return
            resume_version = await self.get_continuation_version(run_id, status)
            await self.run_graph(run_id)
        except Conflict as error:
            await self.handle_conflict(run_id, error, resume_version)
        except Missing as error:
            await self.handle_missing(run_id, error, resume_version)
        except (
            StructuredGenerationFailure,
            ExtractionError,
            TimeoutError,
            DocumentFailure,
        ) as error:
            await self.fail_run(run_id, extraction_failure_code(error), resume_version)
        except StorageUnavailable:
            logger.warning("extraction_database_unavailable run_id=%s", run_id)

    async def get_continuation_version(self, run_id: UUID, status: RunStatus | None) -> int | None:
        if status != RunStatus.COMPLETED or self.clarification_store_context is None:
            return None
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.get_resume_version(run_id)

    async def cancel(self, run_id: UUID, *, interrupted: bool) -> None:
        if not interrupted:
            await self.finish(run_id, RunStatus.CANCELLED)

    async def handle_conflict(
        self, run_id: UUID, error: Conflict, resume_version: int | None = None
    ) -> None:
        if error.code != "extraction_already_running":
            await self.fail_run(run_id, extraction_failure_code(error), resume_version)

    async def handle_missing(
        self, run_id: UUID, error: Missing, resume_version: int | None = None
    ) -> None:
        code: str = (
            "answer_history_unavailable"
            if str(error) == "answer_history"
            else "stored_result_corrupt"
        )
        await self.fail_run(run_id, code, resume_version)

    async def fail_run(self, run_id: UUID, code: str, resume_version: int | None) -> None:
        status: RunStatus | None = await self.finish(run_id, RunStatus.FAILED, code)
        if (
            status != RunStatus.COMPLETED
            or resume_version is None
            or self.clarification_store_context is None
        ):
            return
        store: ClarificationStore
        try:
            async with self.clarification_store_context.open() as store:
                await store.fail_continuation(run_id, resume_version, code)
        except StorageUnavailable:
            logger.warning("extraction_continuation_failure_pending run_id=%s", run_id)

    async def run_graph(self, run_id: UUID) -> None:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            view: ExtractionView = await store.get(run_id)
        async with self.capacity.hold():
            if self.clarification_store_context is None:
                await self.execution.run(
                    partial(self.extraction_graph.run, run_id),
                    timeout=max(0, self.deadline - view.elapsed_seconds),
                )
            else:
                await self.run_segment(run_id)

    async def run_segment(self, run_id: UUID) -> None:
        if self.clarification_store_context is None:
            return
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            elapsed: float = await store.begin_segment(run_id)
        try:
            await self.heartbeat_scheduler.run(
                partial(
                    self.execution.run,
                    partial(self.extraction_graph.run, run_id),
                    timeout=max(0, self.deadline - elapsed),
                ),
                partial(self.heartbeat, run_id),
            )
        finally:
            async with self.clarification_store_context.open() as store:
                await store.heartbeat(run_id, finish=True)

    async def heartbeat(self, run_id: UUID) -> None:
        if self.clarification_store_context is None:
            return
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            await store.heartbeat(run_id)

    async def pending(self) -> list[ExtractionView]:
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            return await store.pending()

    async def recover_run(self, run: ExtractionView) -> bool:
        if run.status == RunStatus.CANCELLING:
            await self.finish(run.id, RunStatus.CANCELLED)
            return False
        return True

    async def recover(self) -> None:
        if self.clarification_store_context is not None:
            store: ClarificationStore
            async with self.clarification_store_context.open() as store:
                await store.recover_waiting()
