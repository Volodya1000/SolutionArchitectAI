"""Real 0027 writes, exact 0028 preservation, then continuation on the current schema."""

import asyncio
import io
import json
import os
import shutil
import subprocess  # nosec B404
import sys
import tarfile
from pathlib import Path
from typing import Final
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from backend.test_helpers.evidence_recovery import EvidenceRecoveryCase, fail_adjacent_quote
from backend.test_helpers.extraction_resources import ExtractionResources
from backend.test_helpers.p03_upgrade import BASELINE, HistoricalCase
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureView,
    SourceCorrection,
)
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryAvailability,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    EvidenceCorrectionAudit,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.di.database import database_url
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from tools.checkpoint_upgrade.phase import (
    CountingHandler,
    ModelCall,
    Snapshot,
    apply_answer,
    model_server,
    resources,
    snapshot,
    verify_historical_requirements,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
ROOT: Final[Path] = Path(__file__).resolve().parents[3]


def migrate(connection: Connection, revision: str) -> None:
    config: Config = Config(str(ROOT / "backend/alembic.ini"))
    config.set_main_option("path_separator", "os")
    config.attributes["connection"] = connection
    if revision == "0027_extraction_retry":
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)


def seed_with_previous_application(directory: Path, port: int) -> None:
    checkout: Path = directory / "old"
    checkout.mkdir()
    # Read only fixed paths from the pinned commit in this repository.
    archive: bytes = subprocess.check_output(  # nosec B603 B607
        [
            "git",
            "archive",
            BASELINE,
            "backend/src",
            "backend/test_helpers",
            "tools/fake_llm",
            "config",
            "backend/alembic.ini",
        ],
        cwd=ROOT,
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(checkout, filter="data")
    # Share the test server harness, keeping all application and store code at 0027.
    phase: Path = Path("tools/checkpoint_upgrade/phase.py")
    (checkout / phase.parent).mkdir(parents=True)
    shutil.copyfile(ROOT / phase, checkout / phase)
    env: dict[str, str] = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("SAA_") or key.startswith("SAA_DATABASE__")
    }
    env["PYTHONPATH"] = os.pathsep.join((str(checkout / "backend/src"), str(checkout)))
    env["SAA_MODE"] = "test"
    completed: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603
        [
            sys.executable,
            str(ROOT / "backend/test_helpers/p03_upgrade.py"),
            str(directory),
            str(port),
        ],
        cwd=checkout,
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert completed.returncode == 0, completed.stderr[-8000:]


async def durable_rows(engine: AsyncEngine) -> dict[str, list[str]]:
    """Include raw checkpoint blobs, all receipts, caches, answers and budget columns."""
    async with engine.connect() as connection:
        tables: list[str] = list(
            (
                await connection.scalars(
                    text(
                        "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                        "AND tablename NOT IN ('alembic_version', 'extraction_evidence_failures') "
                        "ORDER BY tablename"
                    )
                )
            ).all()
        )
        result: dict[str, list[str]] = {}
        for table in tables:
            # Catalog identifiers are validated; no user-supplied SQL reaches this query.
            assert table.isidentifier()
            result[table] = list(
                (
                    await connection.scalars(
                        text(
                            f"SELECT (to_jsonb(t) - 'source_correction_json')::text FROM {table} t "  # nosec B608
                            "ORDER BY 1"
                        )
                    )
                ).all()
            )
        return result


async def continue_history(
    resource: ExtractionResources, name: str, case: HistoricalCase
) -> dict[str, object]:
    run_id: UUID = case.before.extraction.id
    assert Snapshot.model_validate(await snapshot(resource, run_id)) == case.before
    assert (await resource.service.start(case.start)).id == run_id
    service: ClarificationService = await resource.container.get(ClarificationService)
    retry_service: ExtractionRetryService = await resource.container.get(ExtractionRetryService)
    if case.retry is not None:
        first_receipt: ExtractionRetryReceipt
        second_receipt: ExtractionRetryReceipt
        first_receipt, second_receipt = await asyncio.gather(
            retry_service.retry(run_id, case.retry), retry_service.retry(run_id, case.retry)
        )
        assert first_receipt == second_receipt == case.receipt
        assert Snapshot.model_validate(await snapshot(resource, run_id)) == case.before
        changed: ExtractionRetry = ExtractionRetry(
            operation_id=case.retry.operation_id, expected_requests=case.retry.expected_requests + 1
        )
        with pytest.raises(ExtractionRetryConflict, match="operation_payload_changed"):
            await retry_service.retry(run_id, changed)
    if name == "F":
        availability: ExtractionRetryAvailability = await retry_service.availability(run_id)
        assert availability.eligible
        assert availability.failure is None
        assert availability.phase == "clarifications"
        await retry_service.retry(
            run_id,
            ExtractionRetry(
                operation_id=UUID("f67cd13f-a177-4b2d-b56e-a7f157652ba7"),
                expected_requests=case.before.extraction.requests,
            ),
        )
    if name == "E":
        await apply_answer(resource, "E", run_id)
    worker: ExtractionWorker = await resource.container.get(ExtractionWorker)
    await worker.execute(run_id)
    after: Snapshot = Snapshot.model_validate(await snapshot(resource, run_id))
    calls: list[ModelCall] = list(CountingHandler.calls)
    verify_continuation(name, case.before, after, calls)
    if case.answer is not None:
        assert (
            await service.answer(run_id, case.answer.decision.question_id, case.answer.command)
            == case.answer.decision
        )
    if case.retry is not None:
        assert await retry_service.retry(run_id, case.retry) == case.receipt
        assert (await retry_service.availability(run_id)).attempts_used == 1
    await worker.execute(run_id)
    again: Snapshot = Snapshot.model_validate(await snapshot(resource, run_id))
    assert CountingHandler.calls == calls
    assert again.parts == after.parts
    assert again.review_steps == after.review_steps
    assert again.clarification == after.clarification
    assert again.revisions == after.revisions
    assert again.extraction.requests == after.extraction.requests
    if name == "D":
        assert not calls
        assert after.model_dump(
            exclude={"extraction", "extraction_json", "active_seconds"}
        ) == case.before.model_dump(exclude={"extraction", "extraction_json", "active_seconds"})
        assert after.extraction.model_dump(
            exclude={"elapsed_seconds"}
        ) == case.before.extraction.model_dump(exclude={"elapsed_seconds"})

    return {
        "run_id": str(run_id),
        "old_status": case.before.extraction.status,
        "new_status": after.extraction.status,
        "requests": [case.before.extraction.requests, after.extraction.requests],
        "parts": [len(case.before.parts), len(after.parts)],
        "cached_steps": [len(case.before.review_steps), len(after.review_steps)],
        "active_seconds": [case.before.active_seconds, after.active_seconds],
        "calls": [call["kind"] for call in calls],
    }


def verify_continuation(
    name: str, before: Snapshot, after: Snapshot, calls: list[ModelCall]
) -> None:
    assert after.extraction.status == RunStatus.COMPLETED, after.extraction.error_code
    verify_historical_requirements(before, after)
    assert set(before.parts) <= set(after.parts)
    assert set(before.review_steps) <= set(after.review_steps)
    assert after.extraction.requests == before.extraction.requests + len(calls)
    assert 0 <= before.active_seconds <= after.active_seconds < 120
    assert after.extraction.elapsed_seconds >= before.extraction.elapsed_seconds >= 0
    if name not in {"A", "R"}:
        assert before.active_seconds > 0
        assert before.extraction.elapsed_seconds > 0
    assert after.active_started == "None"
    expected_extractions: int = (
        before.extraction.progress.total_parts - len(before.parts) if name in {"A", "R"} else 0
    )
    assert sum(call["kind"] == "extraction" for call in calls) == expected_extractions
    assert all(item in after.clarification.decisions for item in before.clarification.decisions)
    assert all(
        item in after.clarification.completed_cycles
        for item in before.clarification.completed_cycles
    )
    if name in {"B", "E"}:
        assert [cycle.cycle for cycle in after.clarification.completed_cycles] == (
            [0] if name == "B" else [0, 1]
        )
        assert after.clarification.cycle == (0 if name == "B" else 1)
        assert len(after.clarification.decisions) == (1 if name == "B" else 2)
        assert not after.clarification.resume_pending


async def verify_new_recovery(
    resource: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: EvidenceRecoveryCase = await fail_adjacent_quote(resource, monkeypatch)
    retry_service: ExtractionRetryService = await resource.container.get(ExtractionRetryService)
    failure: EvidenceFailureView | None = (await retry_service.availability(case.failed.id)).failure
    assert failure is not None
    assert len(failure.matching_sources) == 1
    command_value: ExtractionRetry = ExtractionRetry(
        operation_id=UUID("56ff54be-8ec2-4c36-ab62-2bbc8f52fc19"),
        expected_requests=case.failed.requests,
        source_correction=SourceCorrection(
            failure_id=failure.id,
            fragment_id=failure.matching_sources[0].fragment_id,
            reason="Проверена историческая база после обновления",
        ),
    )
    before: Snapshot = Snapshot.model_validate(await snapshot(resource, case.failed.id))
    receipt: ExtractionRetryReceipt = await retry_service.retry(case.failed.id, command_value)
    engine: AsyncEngine = await resource.container.get(AsyncEngine)
    await assert_correction_audit(engine, command_value, failure, before)
    for table in ("extraction_retry_operations", "extraction_evidence_failures"):
        await assert_immutable(engine, table)
    worker: ExtractionWorker = await resource.container.get(ExtractionWorker)
    await worker.execute(case.failed.id)
    after: Snapshot = Snapshot.model_validate(await snapshot(resource, case.failed.id))
    assert after.extraction.status == RunStatus.WAITING_INPUT
    assert after.extraction.requirements == before.extraction.requirements
    assert after.parts == before.parts
    assert set(before.review_steps) < set(after.review_steps)
    assert after.extraction.requests == before.extraction.requests + 1
    assert after.active_seconds >= before.active_seconds > 0
    assert case.model.extraction_calls == 1
    assert case.model.question_calls == 2
    assert await retry_service.retry(case.failed.id, command_value) == receipt


async def assert_correction_audit(
    engine: AsyncEngine,
    retry_command: ExtractionRetry,
    failure: EvidenceFailureView,
    before: Snapshot,
) -> None:
    async with engine.connect() as connection:
        payload: str
        previous_snapshot: str
        payload, previous_snapshot = (
            await connection.execute(
                text(
                    "SELECT source_correction_json, previous_snapshot_json FROM extraction_retry_operations WHERE operation_id=:id"
                ),
                {"id": retry_command.operation_id},
            )
        ).one()
        audit: EvidenceCorrectionAudit = EvidenceCorrectionAudit.model_validate_json(payload)
        assert previous_snapshot == before.extraction_json
        assert audit.failure_id == failure.id
        assert audit.previous_source == failure.source
        assert audit.corrected_source == failure.matching_sources[0]
        assert retry_command.source_correction is not None
        assert audit.reason == retry_command.source_correction.reason
        assert audit.actor_name == "Локальный архитектор"


async def assert_immutable(engine: AsyncEngine, table: str) -> None:
    assert table in {"extraction_retry_operations", "extraction_evidence_failures"}
    action: str
    # Identifiers come only from the fixed journal allowlist above.
    for action in (f"UPDATE {table} SET run_id=run_id", f"DELETE FROM {table}"):  # nosec B608
        with pytest.raises(DBAPIError, match="immutable"):
            async with engine.begin() as connection:
                await connection.execute(text(action))


async def upgrade_database(
    engine: AsyncEngine, directory: Path, port: int
) -> tuple[dict[str, HistoricalCase], dict[str, list[str]]]:
    async with engine.begin() as connection:
        await connection.run_sync(migrate, "0027_extraction_retry")
    await asyncio.to_thread(seed_with_previous_application, directory, port)
    historical: dict[str, HistoricalCase] = TypeAdapter(dict[str, HistoricalCase]).validate_json(
        (directory / "history.json").read_bytes()
    )
    # These are projections of the running application, not persisted historical
    # fields. The pinned pipeline, raw SQL snapshots and checkpoints stay exact.
    for case in historical.values():
        assert case.before.extraction.pipeline_versions != current_extraction_pipeline_versions()
        case.before.extraction.configuration_current = False
        case.before.extraction.current_pipeline_versions = current_extraction_pipeline_versions()
    before: dict[str, list[str]] = await durable_rows(engine)
    assert before["checkpoints"]
    assert before["checkpoint_blobs"]
    assert before["clarification_decisions"]
    assert before["clarification_review_steps"]
    assert len(before["extraction_retry_operations"]) == 1
    async with engine.begin() as connection:
        assert (
            await connection.scalar(text("SELECT version_num FROM alembic_version"))
            == "0027_extraction_retry"
        )
        await connection.run_sync(migrate, "0028_evidence_recovery")
    assert await durable_rows(engine) == before
    # Keep the byte-for-byte 0028 boundary above. Current stores also require
    # later columns (e.g. document_versions.archived_at) to resume the run.
    async with engine.begin() as connection:
        await connection.run_sync(migrate, "head")
        assert (
            await connection.scalar(
                text("SELECT bool_and(archived_at IS NULL) FROM document_versions")
            )
            is True
        )
    return historical, before


async def test_populated_0027_database_survives_upgrade_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The autouse fixture supplies a dedicated per-test PostgreSQL database.
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        historical: dict[str, HistoricalCase]
        before: dict[str, list[str]]
        results: dict[str, dict[str, object]] = {}
        resource: ExtractionResources
        port: int
        # Both versions store the model endpoint. Keep the same socket through migration.
        async with model_server(0) as port:
            historical, before = await upgrade_database(engine, tmp_path, port)
            async with resources(tmp_path, port) as resource:
                for name, case in historical.items():
                    CountingHandler.calls = []
                    results[name] = await continue_history(resource, name, case)
                await verify_new_recovery(resource, monkeypatch)
        (tmp_path / "result.json").write_text(
            json.dumps(
                {
                    "baseline": BASELINE,
                    "scenarios": results,
                    "preserved_rows": {table: len(rows) for table, rows in before.items()},
                    "new_recovery": "passed: manual correction, audit, immutable journals",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        final_rows: dict[str, list[str]] = await durable_rows(engine)
        assert set(before["extraction_retry_operations"]) <= set(
            final_rows["extraction_retry_operations"]
        )
    finally:
        await engine.dispose()
