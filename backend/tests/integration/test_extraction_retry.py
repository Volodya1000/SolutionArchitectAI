from dataclasses import dataclass, field
from typing import Final, Protocol
from uuid import UUID, uuid4

import httpx
import pytest
from dishka import AsyncContainer, make_async_container
from fastapi import FastAPI
from pydantic import BaseModel

from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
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
        if schema.__name__ == "RequirementsExtraction":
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
