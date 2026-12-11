"""Completed analysis reads must not depend on worker cleanup timing."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Final
from uuid import uuid4

import httpx
import pytest
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.clarification_models import CompletedCycle
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.infrastructure.workers.heartbeat import AsyncioHeartbeatScheduler
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
DRAFT_URL: Final[str] = "/api/tasks/10000000-0000-4000-8000-000000000002/architecture-draft"


def install_cleanup_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[asyncio.Event, asyncio.Event]:
    cleanup_pending: asyncio.Event = asyncio.Event()
    release_cleanup: asyncio.Event = asyncio.Event()
    schedule: Callable[
        [AsyncioHeartbeatScheduler, Callable[[], Awaitable[None]], Callable[[], Awaitable[None]]],
        Awaitable[None],
    ] = AsyncioHeartbeatScheduler.run

    async def hold_cleanup(
        scheduler: AsyncioHeartbeatScheduler,
        operation: Callable[[], Awaitable[None]],
        heartbeat: Callable[[], Awaitable[None]],
    ) -> None:
        await schedule(scheduler, operation, heartbeat)
        # A heartbeat already scheduled at completion must not reopen the clock.
        await heartbeat()
        cleanup_pending.set()
        await release_cleanup.wait()

    monkeypatch.setattr(AsyncioHeartbeatScheduler, "run", hold_cleanup)
    return cleanup_pending, release_cleanup


async def assert_closed_timing(
    sessions: async_sessionmaker[AsyncSession], extraction: ExtractionView
) -> None:
    session: AsyncSession
    async with sessions() as session:
        state: ClarificationRunRow | None = await session.get(ClarificationRunRow, extraction.id)
        assert state is not None
        assert state.active_started is None
        assert state.active_seconds == extraction.elapsed_seconds


async def assert_exact_import_replays(
    client: httpx.AsyncClient, command: dict[str, object], initial: DraftView
) -> None:
    replay: httpx.Response = await client.post(f"{DRAFT_URL}/import-analysis", json=command)
    assert replay.status_code == 200, replay.text
    assert DraftView.model_validate_json(replay.content) == initial
    fresh: httpx.Response = await client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            **command,
            "operation_id": str(uuid4()),
            "expected_version": 1,
        },
    )
    assert fresh.status_code == 200, fresh.text
    assert DraftView.model_validate_json(fresh.content) == initial


async def test_completed_analysis_import_is_stable_before_worker_cleanup(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cleanup_pending: asyncio.Event
    release_cleanup: asyncio.Event
    cleanup_pending, release_cleanup = install_cleanup_delay(monkeypatch)
    try:
        extraction: ExtractionView = (await complete_reporting_analysis(analysis_client))[1]
        async with asyncio.timeout(10):
            await cleanup_pending.wait()
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(extraction.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
        }
        imported: httpx.Response = await analysis_client.post(
            f"{DRAFT_URL}/import-analysis", json=command
        )
        assert imported.status_code == 200, imported.text
        initial: DraftView = DraftView.model_validate_json(imported.content)
        assert initial.model is not None
        assert initial.model.analysis is not None
        await assert_closed_timing(analysis_sessions, extraction)
        release_cleanup.set()
        await assert_exact_import_replays(analysis_client, command, initial)
    finally:
        release_cleanup.set()


async def test_import_rejects_evidence_changed_during_source_verification(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extraction: ExtractionView = (await complete_reporting_analysis(analysis_client))[1]
    verify: Callable[
        [SourcePinService, RepositoryScope, tuple[SourcePin, ...]],
        Awaitable[tuple[SourceVerification, ...]],
    ] = SourcePinService.verify_source_pins

    async def change_evidence(
        service: SourcePinService, scope: RepositoryScope, pins: tuple[SourcePin, ...]
    ) -> tuple[SourceVerification, ...]:
        results: tuple[SourceVerification, ...] = await verify(service, scope, pins)
        session: AsyncSession
        async with analysis_sessions() as session, session.begin():
            row: ExtractionRow | None = await session.get(ExtractionRow, extraction.id)
            state: ClarificationRunRow | None = await session.get(
                ClarificationRunRow, extraction.id
            )
            assert row is not None
            assert state is not None
            snapshot: ExtractionView = ExtractionView.model_validate_json(row.snapshot_json)
            snapshot.requirements[0].sources[0].quote += " Changed after verification."
            row.snapshot_json = snapshot.model_dump_json()
            completed: list[CompletedCycle] = TypeAdapter(list[CompletedCycle]).validate_json(
                state.completed_json
            )
            state.completed_json = (
                TypeAdapter(list[CompletedCycle])
                .dump_json(
                    [
                        CompletedCycle(
                            cycle=cycle.cycle,
                            completed_at=cycle.completed_at,
                            decision_ids=cycle.decision_ids,
                            requirements=snapshot.requirements,
                        )
                        for cycle in completed
                    ]
                )
                .decode()
            )
        return results

    monkeypatch.setattr(SourcePinService, "verify_source_pins", change_evidence)
    imported: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(extraction.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
        },
    )
    assert imported.status_code == 409, imported.text
    assert imported.json() == {
        "code": "analysis_version_conflict",
        "message": "Analysis changed during source verification",
    }
    assert (await analysis_client.get(DRAFT_URL)).status_code == 404
