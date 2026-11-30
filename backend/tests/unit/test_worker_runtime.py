import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.internal.workflows.extraction.execution import (
    ExtractionExecutionWorkflow,
)
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.internal.workflows.transactions import (
    DirectTransactionRunner,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionGraph,
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.infrastructure.workers.heartbeat import AsyncioHeartbeatScheduler

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


async def test_shared_generation_capacity_bounds_independent_consumers_and_releases_cancelled_slot() -> (
    None
):
    capacity: GenerationCapacity = GenerationCapacity(1)
    entered: asyncio.Event = asyncio.Event()
    waiting: asyncio.Event = asyncio.Event()
    acquired: asyncio.Event = asyncio.Event()

    async def first() -> None:
        async with capacity.hold():
            entered.set()
            await asyncio.Event().wait()

    async def second() -> None:
        waiting.set()
        async with capacity.hold():
            acquired.set()

    async with asyncio.timeout(1), asyncio.TaskGroup() as group:
        owner: asyncio.Task[None] = group.create_task(first())
        await entered.wait()
        group.create_task(second())
        await waiting.wait()
        assert not acquired.is_set()
        owner.cancel()
    assert acquired.is_set()
    assert not capacity.slots.locked()


@pytest.mark.parametrize("interrupted", [False, True])
async def test_extraction_worker_releases_active_job_and_reports_cancellation_reason(
    interrupted: bool,
) -> None:
    entered: asyncio.Event = asyncio.Event()
    workflow: MagicMock = MagicMock(spec=ExtractionExecutionWorkflow)

    async def execute(_run_id: UUID) -> None:
        entered.set()
        await asyncio.Event().wait()

    workflow.execute = AsyncMock(side_effect=execute)
    workflow.cancel = AsyncMock()
    worker: ExtractionWorker = ExtractionWorker(workflow, GenerationCapacity(1))
    run: MagicMock = MagicMock(spec=ExtractionView)
    run.id = uuid4()
    run.status = RunStatus.QUEUED
    async with asyncio.timeout(1), asyncio.TaskGroup() as group:
        await worker.dispatch_run(group, run)
        await entered.wait()
        assert set(worker.active) == {run.id}
        if interrupted:
            worker.stopping.set()
            worker.active[run.id].cancel()
        else:
            run.status = RunStatus.CANCELLING
            await worker.dispatch_run(group, run)
    workflow.cancel.assert_awaited_once_with(run.id, interrupted=interrupted)
    assert not worker.active


async def test_heartbeat_task_is_drained_when_operation_is_cancelled() -> None:
    entered: asyncio.Event = asyncio.Event()
    scheduler: AsyncioHeartbeatScheduler = AsyncioHeartbeatScheduler()
    heartbeat_cancelled: asyncio.Event = asyncio.Event()

    async def operation() -> None:
        await asyncio.Event().wait()

    async def heartbeat() -> None:
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            heartbeat_cancelled.set()

    async with asyncio.timeout(2), asyncio.TaskGroup() as group:
        task: asyncio.Task[None] = group.create_task(scheduler.run(operation, heartbeat))
        await entered.wait()
        task.cancel()
    assert task.cancelled()
    assert heartbeat_cancelled.is_set()


@pytest.mark.parametrize("interrupted", [False, True])
async def test_extraction_shutdown_preserves_checkpoint_but_user_cancel_sets_status(
    interrupted: bool,
) -> None:
    extraction_store: MagicMock = MagicMock(spec=ExtractionStore)
    extraction_store.set_status = AsyncMock(
        return_value=MagicMock(spec=ExtractionView, status=RunStatus.CANCELLED)
    )

    @asynccontextmanager
    async def open_store() -> AsyncIterator[ExtractionStore]:
        yield extraction_store

    store_context: MagicMock = MagicMock(spec=StoreContext)
    store_context.open = open_store
    capacity: GenerationCapacity = GenerationCapacity(1)
    workflow: ExtractionExecutionWorkflow = ExtractionExecutionWorkflow(
        store_context,
        MagicMock(spec=ExtractionGraph),
        GenerationRuntime(
            capacity,
            AsyncioTechnicalExecution(),
            TenacityRetryExecutor(),
            DirectTransactionRunner(),
        ),
        30,
        heartbeat_scheduler=AsyncioHeartbeatScheduler(),
    )
    run_id: UUID = uuid4()
    await workflow.cancel(run_id, interrupted=interrupted)
    if interrupted:
        extraction_store.set_status.assert_not_awaited()
    else:
        extraction_store.set_status.assert_awaited_once_with(run_id, RunStatus.CANCELLED, None)
