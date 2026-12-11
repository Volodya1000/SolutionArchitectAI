import asyncio
from dataclasses import replace
from functools import partial
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.workflows.extraction_context_assembler import (
    ExtractionContextAssembler,
)
from solution_architect_ai.application.internal.workflows.extraction_steps import ExtractionSteps
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryAvailability,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.extraction_retry_protocols import (
    ExtractionRetryStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.extractions.extraction_retry_models import ExtractionRetryRow
from solution_architect_ai.persistence.extractions.extraction_retry_store import (
    SqlAlchemyExtractionRetryStore,
)
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def prepared_failure(
    resources: ExtractionResources,
) -> tuple[ExtractionView, DocumentVersionView]:
    version: DocumentVersionView = await upload(resources)
    run: ExtractionView = await resources.start([version.version_id])
    await resources.running(run.id)
    steps: ExtractionSteps = await resources.container.get(ExtractionSteps)
    await steps.prepare(run.id)
    store: ExtractionStore
    async with resources.stores.open() as store:
        await store.set_status(run.id, RunStatus.FAILED, "unavailable")
    return await resources.view(run.id), version


async def test_committed_retry_receipt_survives_a_corrupt_mutable_snapshot(
    resources: ExtractionResources,
) -> None:
    run: ExtractionView
    run, _ = await prepared_failure(resources)
    service: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    command: ExtractionRetry = ExtractionRetry(operation_id=uuid4(), expected_requests=0)
    receipt: ExtractionRetryReceipt = await service.retry(run.id, command)
    engine: AsyncEngine = await resources.container.get(AsyncEngine)
    async with engine.begin() as connection:
        original: str | None = await connection.scalar(
            select(ExtractionRow.snapshot_json).where(ExtractionRow.id == run.id)
        )
        await connection.execute(
            update(ExtractionRow).where(ExtractionRow.id == run.id).values(snapshot_json="{")
        )
    try:
        assert await service.retry(run.id, command) == receipt
    finally:
        async with engine.begin() as connection:
            await connection.execute(
                update(ExtractionRow)
                .where(ExtractionRow.id == run.id)
                .values(snapshot_json=original)
            )


async def reject_without_mutation(
    resources: ExtractionResources, run: ExtractionView, reason: str
) -> None:
    service: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    before: ExtractionView = await resources.view(run.id)
    availability: ExtractionRetryAvailability = await service.availability(run.id)
    assert availability.eligible is False
    assert availability.reason == reason
    with pytest.raises(ExtractionRetryConflict, match=f"^{reason}$"):
        await service.retry(
            run.id, ExtractionRetry(operation_id=uuid4(), expected_requests=before.requests)
        )
    assert (await resources.view(run.id)).model_dump() == before.model_dump()
    assert (await service.availability(run.id)).attempts_used == 0


@pytest.mark.parametrize("same_operation", [True, False])
async def test_concurrent_retry_commands_reserve_one_durable_attempt(
    resources: ExtractionResources,
    same_operation: bool,
) -> None:
    run: ExtractionView
    run, _ = await prepared_failure(resources)
    service: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    first: ExtractionRetry = ExtractionRetry(operation_id=uuid4(), expected_requests=0)
    second: ExtractionRetry = (
        first if same_operation else ExtractionRetry(operation_id=uuid4(), expected_requests=0)
    )
    sessions: async_sessionmaker[AsyncSession] = await resources.container.get(
        async_sessionmaker[AsyncSession]
    )
    async with sessions() as session:
        original_snapshot: str | None = await session.scalar(
            select(ExtractionRow.snapshot_json).where(ExtractionRow.id == run.id)
        )

    async def execute(command: ExtractionRetry) -> ExtractionRetryReceipt | str:
        try:
            return await service.retry(run.id, command)
        except ExtractionRetryConflict as error:
            return error.code

    outcomes: list[ExtractionRetryReceipt | str] = list(
        await asyncio.gather(execute(first), execute(second))
    )
    receipts: list[ExtractionRetryReceipt] = [
        item for item in outcomes if isinstance(item, ExtractionRetryReceipt)
    ]
    assert len(receipts) == (2 if same_operation else 1)
    assert all(receipt == receipts[0] for receipt in receipts)
    if not same_operation:
        assert "status_not_retryable" in outcomes
    assert (await service.availability(run.id)).attempts_used == 1
    async with sessions() as session:
        rows: list[ExtractionRetryRow] = list(
            await session.scalars(
                select(ExtractionRetryRow).where(ExtractionRetryRow.run_id == run.id)
            )
        )
        assert len(rows) == 1
        assert rows[0].previous_snapshot_json == original_snapshot


async def test_two_explicit_retries_exhaust_limit_and_replay_does_not_consume_it(
    resources: ExtractionResources,
) -> None:
    run: ExtractionView
    run, _ = await prepared_failure(resources)
    service: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    for expected_number in (1, 2):
        command: ExtractionRetry = ExtractionRetry(operation_id=uuid4(), expected_requests=0)
        receipt: ExtractionRetryReceipt = await service.retry(run.id, command)
        assert receipt.retry_number == expected_number
        assert await service.retry(run.id, command) == receipt
        await resources.running(run.id)
        store: ExtractionStore
        async with resources.stores.open() as store:
            await store.set_status(run.id, RunStatus.FAILED, "timeout")
    availability: ExtractionRetryAvailability = await service.availability(run.id)
    assert availability.attempts_used == 2
    assert availability.reason == "attempt_limit"
    with pytest.raises(ExtractionRetryConflict, match="attempt_limit"):
        await service.retry(run.id, ExtractionRetry(operation_id=uuid4(), expected_requests=0))


async def test_retry_rejects_stale_request_count_and_operation_payload_reuse(
    resources: ExtractionResources,
) -> None:
    run: ExtractionView
    run, _ = await prepared_failure(resources)
    service: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    with pytest.raises(ExtractionRetryConflict, match="expected_requests_changed"):
        await service.retry(run.id, ExtractionRetry(operation_id=uuid4(), expected_requests=1))
    command: ExtractionRetry = ExtractionRetry(operation_id=uuid4(), expected_requests=0)
    await service.retry(run.id, command)
    with pytest.raises(ExtractionRetryConflict, match="operation_payload_changed"):
        await service.retry(
            run.id, ExtractionRetry(operation_id=command.operation_id, expected_requests=1)
        )
    assert (await service.availability(run.id)).attempts_used == 1


@pytest.mark.parametrize("change", ["profile", "plan", "source", "pipeline"])
async def test_changed_retry_inputs_reject_without_requeue_or_request(
    resources: ExtractionResources,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    run: ExtractionView
    version: DocumentVersionView
    run, version = await prepared_failure(resources)
    assembler: ExtractionContextAssembler = await resources.container.get(
        ExtractionContextAssembler
    )
    reason: str = "configuration_changed"
    if change == "profile":
        monkeypatch.setattr(
            assembler,
            "extraction_policy",
            replace(assembler.extraction_policy, config_digest="changed-profile"),
        )
    elif change == "plan":
        monkeypatch.setattr(
            assembler.extraction_context_builder,
            "schema",
            assembler.extraction_context_builder.schema + " ",
        )
        reason = "context_changed"
    elif change == "source":
        (resources.settings.storage.root / version.storage_key).write_bytes(b"changed source bytes")
        reason = "source_changed"
    else:
        engine: AsyncEngine = await resources.container.get(AsyncEngine)
        changed: ExtractionView = ExtractionView.model_validate(
            {**run.model_dump(), "pipeline_versions": None}
        )
        async with engine.begin() as connection:
            await connection.execute(
                update(ExtractionRow)
                .where(ExtractionRow.id == run.id)
                .values(snapshot_json=changed.model_dump_json())
            )
    await reject_without_mutation(resources, run, reason)


@pytest.mark.parametrize("exhausted", ["requests", "active_seconds"])
async def test_retry_checks_durable_cumulative_budgets(
    resources: ExtractionResources,
    exhausted: str,
) -> None:
    run: ExtractionView
    run, _ = await prepared_failure(resources)
    sessions: async_sessionmaker[AsyncSession] = await resources.container.get(
        async_sessionmaker[AsyncSession]
    )
    async with sessions.begin() as session:
        if exhausted == "requests":
            await session.execute(
                update(ExtractionRow).where(ExtractionRow.id == run.id).values(requests=128)
            )
        else:
            session.add(ClarificationRunRow(run_id=run.id, history_id=run.id, active_seconds=120))
    await reject_without_mutation(
        resources,
        run,
        "request_budget_exhausted" if exhausted == "requests" else "deadline_exhausted",
    )


async def test_readonly_and_foreign_task_cannot_authorize_retry(
    resources: ExtractionResources,
) -> None:
    run: ExtractionView
    run, _ = await prepared_failure(resources)
    stores: StoreContext[ExtractionRetryStore] = await resources.container.get(
        StoreContext[ExtractionRetryStore]
    )
    assembler: ExtractionContextAssembler = await resources.container.get(
        ExtractionContextAssembler
    )
    actor: ActorContext = await resources.container.get(ActorContext)
    readonly: ExtractionRetryService = ExtractionRetryService(
        stores, assembler, replace(actor, can_write=False)
    )
    assert (await readonly.availability(run.id)).reason == "permission_denied"
    command: ExtractionRetry = ExtractionRetry(operation_id=uuid4(), expected_requests=0)
    with pytest.raises(PermissionDenied):
        await readonly.retry(run.id, command)
    sessions: async_sessionmaker[AsyncSession] = await resources.container.get(
        async_sessionmaker[AsyncSession]
    )
    foreign: ExtractionRetryService = ExtractionRetryService(
        SqlAlchemyStoreContext(sessions, partial(SqlAlchemyExtractionRetryStore, task_id=uuid4())),
        assembler,
        actor,
    )
    with pytest.raises(Missing):
        await foreign.retry(run.id, command)
    assert (await resources.view(run.id)).model_dump() == run.model_dump()
