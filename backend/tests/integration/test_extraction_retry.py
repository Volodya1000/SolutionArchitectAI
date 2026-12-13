import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Protocol
from uuid import UUID, uuid4

import httpx
import pytest
from dishka import AsyncContainer, make_async_container
from fastapi import FastAPI
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.evidence_recovery import EvidenceRecoveryCase, fail_adjacent_quote
from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ClassifiedInventory,
    ExtractiveInventory,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureView,
    SourceCorrection,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryAvailability,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    EvidenceCorrectionAudit,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.extractions.extraction_retry_models import ExtractionRetryRow
from solution_architect_ai.presentation.dependencies.conversations import extraction_retry_service

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


class ModelInvocation(Protocol):
    async def __call__[T: BaseModel](
        self, model: LangChainStructuredModel, request: StructuredRequest, schema: type[T], /
    ) -> StructuredResponse[T]: ...


@dataclass
class ModelControl:
    inputs: list[str] = field(default_factory=list)
    available: bool = False


@dataclass(frozen=True)
class RetryCase:
    failed: ExtractionView
    parts: list[PartResult]
    model: ModelControl


async def restore_resources(resources: ExtractionResources) -> AsyncContainer:
    await resources.container.close()
    restored: AsyncContainer = make_async_container(
        AppProvider(),
        DocumentProvider(),
        ExtractionProvider(),
        context={Settings: resources.settings},
    )
    resources.container = restored
    resources.stores = await restored.get(StoreContext[ExtractionStore])
    resources.service = await restored.get(RequirementsExtractionService)
    return restored


async def saved_parts(resources: ExtractionResources, run_id: UUID) -> list[PartResult]:
    store: ExtractionStore
    async with resources.stores.open() as store:
        return await store.parts(run_id)


async def stored_extraction_snapshot(resources: ExtractionResources, run_id: UUID) -> str:
    sessions: async_sessionmaker[AsyncSession] = await resources.container.get(
        async_sessionmaker[AsyncSession]
    )
    async with sessions() as session:
        snapshot: str | None = await session.scalar(
            select(ExtractionRow.snapshot_json).where(ExtractionRow.id == run_id)
        )
    assert snapshot is not None
    return snapshot


async def assert_source_correction_audit(
    resources: ExtractionResources,
    command: ExtractionRetry,
    failure: EvidenceFailureView,
    previous_snapshot: str,
) -> None:
    sessions: async_sessionmaker[AsyncSession] = await resources.container.get(
        async_sessionmaker[AsyncSession]
    )
    async with sessions() as session:
        journal: ExtractionRetryRow | None = await session.scalar(
            select(ExtractionRetryRow).where(
                ExtractionRetryRow.operation_id == command.operation_id
            )
        )
        assert journal is not None
        assert journal.source_correction_json is not None
        audit: EvidenceCorrectionAudit = EvidenceCorrectionAudit.model_validate_json(
            journal.source_correction_json
        )
        assert audit.failure_id == failure.id
        assert audit.actor_name == "Локальный архитектор"
        assert audit.reason == "Проверена дословная цитата в соседнем абзаце"
        assert audit.previous_source == failure.source
        assert audit.corrected_source == failure.matching_sources[0]
        assert journal.previous_snapshot_json == previous_snapshot


async def verify_completion(
    resources: ExtractionResources, failed: ExtractionView, before: list[PartResult]
) -> ExtractionView:
    completed: ExtractionView = await resources.view(failed.id)
    assert completed.status == RunStatus.COMPLETED, (completed.error_code, completed.progress)
    assert completed.network_failures == failed.network_failures
    assert completed.requests > failed.requests
    assert {item.id for item in before[0].requirements} <= {
        item.id for item in completed.requirements
    }
    after: list[PartResult] = await saved_parts(resources, failed.id)
    assert len(after) == len({part.part_id for part in after}) == completed.progress.total_parts
    assert next(part for part in after if part.part_id == before[0].part_id) == before[0]
    return completed


async def partial_checkpoint(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> RetryCase:
    # Removing retry registration or replaying a saved part must break this scenario.
    large: str = "\n\n".join(
        f"## Section {index}\nThe system shall retain report {index}. "
        + "An explicit processing requirement. " * 70
        for index in range(6)
    )
    version: DocumentVersionView = await upload(resources, large)
    run: ExtractionView = await resources.start([version.version_id])
    original: ModelInvocation = LangChainStructuredModel.invoke
    control: ModelControl = ModelControl()

    async def transient[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        if issubclass(schema, (RequirementsExtraction, ExtractiveInventory, ClassifiedInventory)):
            control.inputs.append(request.messages[-1].content)
            if len(control.inputs) > 1 and not control.available:
                raise StructuredGenerationFailure(StructuredErrorCode.UNAVAILABLE, retryable=True)
        return await original(model, request, schema)

    monkeypatch.setattr(LangChainStructuredModel, "invoke", transient)
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    await worker.execute(run.id)
    failed: ExtractionView = await resources.view(run.id)
    before: list[PartResult] = await saved_parts(resources, run.id)
    assert failed.status == RunStatus.FAILED
    assert failed.error_code == "unavailable"
    assert failed.progress.completed_parts == len(before) == 1
    assert failed.progress.total_parts > 1
    assert failed.network_failures == 1
    return RetryCase(failed, before, control)


async def test_public_retry_continues_saved_checkpoint_without_regenerating_its_first_part(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: RetryCase = await partial_checkpoint(resources, monkeypatch)
    command: dict[str, str | int] = {
        "operation_id": str(uuid4()),
        "expected_requests": case.failed.requests,
    }

    restored: AsyncContainer = await restore_resources(resources)
    app: FastAPI = create_app()

    async def provider() -> ExtractionRetryService:
        return await restored.get(ExtractionRetryService)

    app.dependency_overrides[extraction_retry_service] = provider
    case.model.available = True
    path: str = f"/api/extractions/{case.failed.id}/retry"
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response: httpx.Response = await client.get(path)
            assert response.status_code == 200
            assert response.json()["eligible"] is True
            assert response.headers["cache-control"] == "private, no-store"
            assert response.headers["x-content-type-options"] == "nosniff"
            invalid: httpx.Response = await client.post(
                path, json={**command, "expected_requests": -1}
            )
            assert invalid.status_code == 422
            assert invalid.headers["cache-control"] == "private, no-store"
            assert invalid.headers["x-content-type-options"] == "nosniff"
            response = await client.post(path, json=command)
            assert response.status_code == 202, response.text
            assert response.headers["cache-control"] == "private, no-store"
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.json()["retry_number"] == 1
            assert response.json()["run_id"] == str(case.failed.id)
            assert (await resources.view(case.failed.id)).status == RunStatus.QUEUED
            resumed: ExtractionWorker = await restored.get(ExtractionWorker)
            await resumed.execute(case.failed.id)
            completed: ExtractionView = await verify_completion(resources, case.failed, case.parts)
            assert case.model.inputs.count(case.model.inputs[0]) == 1
            replay: httpx.Response = await client.post(path, json=command)
            assert replay.status_code == 202
            assert replay.json() == response.json()
            assert (await resources.view(case.failed.id)).model_dump() == completed.model_dump()
    finally:
        await app.state.dishka_container.close()


async def test_evidence_retry_preserves_saved_candidates_and_only_repeats_failed_questions(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: EvidenceRecoveryCase = await fail_adjacent_quote(resources, monkeypatch)
    retry: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    assert (await retry.availability(case.failed.id)).eligible
    case.model.available = True
    command: ExtractionRetry = ExtractionRetry(
        operation_id=uuid4(), expected_requests=case.failed.requests
    )
    receipt: ExtractionRetryReceipt = await retry.retry(case.failed.id, command)
    restored: AsyncContainer = await restore_resources(resources)
    worker: ExtractionWorker = await restored.get(ExtractionWorker)
    await worker.execute(case.failed.id)
    result: ExtractionView = await resources.view(case.failed.id)
    assert result.status in {RunStatus.WAITING_INPUT, RunStatus.COMPLETED}, result.error_code
    assert result.requirements == case.failed.requirements
    assert await saved_parts(resources, result.id) == case.parts
    assert case.model.extraction_calls == 1
    assert case.model.question_calls == 3
    assert result.corrections == case.failed.corrections == 1
    retry = await restored.get(ExtractionRetryService)
    assert await retry.retry(result.id, command) == receipt
    assert await resources.view(result.id) == result


async def test_adjacent_source_correction_survives_restart_and_preserves_failed_attempt(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: EvidenceRecoveryCase = await fail_adjacent_quote(resources, monkeypatch)
    restored: AsyncContainer = await restore_resources(resources)
    retry: ExtractionRetryService = await restored.get(ExtractionRetryService)
    availability: ExtractionRetryAvailability = await retry.availability(case.failed.id)
    failure: EvidenceFailureView | None = availability.failure
    assert failure is not None
    assert failure.source.status == "unverified"
    assert failure.source.reason == "quote_not_in_context"
    assert len(failure.matching_sources) == 1
    assert availability.saved_requirements == len(case.failed.requirements) > 0
    assert availability.phase == "clarifications"
    before_snapshot: str = await stored_extraction_snapshot(resources, case.failed.id)
    command: ExtractionRetry = ExtractionRetry(
        operation_id=uuid4(),
        expected_requests=case.failed.requests,
        source_correction=SourceCorrection(
            failure_id=failure.id,
            fragment_id=failure.matching_sources[0].fragment_id,
            reason="Проверена дословная цитата в соседнем абзаце",
        ),
    )
    first_receipt: ExtractionRetryReceipt
    second_receipt: ExtractionRetryReceipt
    first_receipt, second_receipt = await asyncio.gather(
        retry.retry(case.failed.id, command), retry.retry(case.failed.id, command)
    )
    assert second_receipt == first_receipt
    restored = await restore_resources(resources)
    worker: ExtractionWorker = await restored.get(ExtractionWorker)
    await worker.execute(case.failed.id)
    result: ExtractionView = await resources.view(case.failed.id)
    assert result.status in {RunStatus.COMPLETED, RunStatus.WAITING_INPUT}, result.error_code
    assert result.requirements == case.failed.requirements
    assert all(requirement.status == "needs_review" for requirement in result.requirements)
    assert await saved_parts(resources, result.id) == case.parts
    assert case.model.extraction_calls == 1
    assert case.model.question_calls == 2
    assert result.corrections == case.failed.corrections == 1
    await assert_source_correction_audit(resources, command, failure, before_snapshot)


async def test_repeated_invalid_evidence_exhausts_only_two_explicit_retries(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: EvidenceRecoveryCase = await fail_adjacent_quote(resources, monkeypatch)
    retry: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    retry_number: int
    for retry_number in (1, 2):
        before: ExtractionView = await resources.view(case.failed.id)
        receipt: ExtractionRetryReceipt = await retry.retry(
            before.id, ExtractionRetry(operation_id=uuid4(), expected_requests=before.requests)
        )
        assert receipt.retry_number == retry_number
        await worker.execute(before.id)
        after: ExtractionView = await resources.view(before.id)
        assert after.status == RunStatus.FAILED
        assert after.error_code == "evidence_invalid"
        assert after.requests == before.requests + 1
        assert after.corrections == before.corrections == 1
        assert after.requirements == before.requirements
    availability: ExtractionRetryAvailability = await retry.availability(case.failed.id)
    assert availability.reason == "attempt_limit"
    assert availability.attempts_used == 2
    with pytest.raises(ExtractionRetryConflict, match="attempt_limit"):
        await retry.retry(
            case.failed.id,
            ExtractionRetry(operation_id=uuid4(), expected_requests=availability.expected_requests),
        )
    assert case.model.extraction_calls == 1
    assert case.model.question_calls == 4


@pytest.mark.parametrize("source_change", ["missing", "changed"])
async def test_worker_rechecks_original_after_source_correction_without_restarting_process(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch, source_change: str
) -> None:
    case: EvidenceRecoveryCase = await fail_adjacent_quote(resources, monkeypatch)
    retry: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    admission: ExtractionRetryAvailability = await retry.availability(case.failed.id)
    failure: EvidenceFailureView | None = admission.failure
    assert failure is not None
    command: ExtractionRetry = ExtractionRetry(
        operation_id=uuid4(),
        expected_requests=case.failed.requests,
        source_correction=SourceCorrection(
            failure_id=failure.id,
            fragment_id=failure.matching_sources[0].fragment_id,
            reason="Проверен соседний фрагмент",
        ),
    )
    receipt: ExtractionRetryReceipt = await retry.retry(case.failed.id, command)
    source_id: UUID | None = failure.source.version_id
    assert source_id is not None
    version: DocumentVersionView = await resources.documents.get_version(source_id)
    original: Path = resources.settings.storage.root / version.storage_key
    if source_change == "missing":
        await asyncio.to_thread(original.unlink)
    else:
        await asyncio.to_thread(original.write_bytes, b"changed immutable source")
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    await worker.execute(case.failed.id)
    result: ExtractionView = await resources.view(case.failed.id)
    assert result.status == RunStatus.FAILED
    assert result.error_code == (
        "document_file_missing" if source_change == "missing" else "document_file_corrupt"
    )
    assert result.requests == case.failed.requests
    expected_requirements: list[RequirementView] = [
        RequirementView.model_validate(
            {
                **requirement.model_dump(),
                "sources": [
                    {
                        **source.model_dump(),
                        "status": "unverified",
                        "reason": result.error_code,
                    }
                    for source in requirement.sources
                ],
            }
        )
        for requirement in case.failed.requirements
    ]
    assert result.requirements == expected_requirements
    assert await saved_parts(resources, result.id) == case.parts
    assert case.model.question_calls == 2
    assert case.model.extraction_calls == 1
    assert await retry.retry(result.id, command) == receipt
