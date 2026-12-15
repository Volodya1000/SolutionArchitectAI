"""Current source-selection contract, real PostgreSQL, deterministic model transport."""

from typing import Final

import pytest
from dishka import AsyncContainer, make_async_container

from backend.test_helpers.clarification_graph import answer
from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_current_selection_answer_and_same_version_history_survive_restart(
    resources: ExtractionResources,
) -> None:
    version: DocumentVersionView = await upload(
        resources,
        "# Decision\n\nR-04 [clarification:one] A failure policy requires an owner decision.",
    )
    run: ExtractionView = await resources.start([version.version_id])
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    service: ClarificationService = await resources.container.get(ClarificationService)
    await worker.execute(run.id)
    before: ClarificationView = await service.get(run.id)
    assert (await resources.view(run.id)).status == RunStatus.WAITING_INPUT
    assert len(before.questions) == 1
    assert before.questions[0].sources
    assert all(
        source.status == "verified" and source.version_id == version.version_id
        for source in before.questions[0].sources
    )
    assert (await resources.view(run.id)).pipeline_versions is not None
    assert (await resources.view(run.id)).contract_version == "requirements-8"
    assert before.metadata is not None
    assert before.metadata.contract_version == "clarification-3"
    assert (
        await resources.view(run.id)
    ).pipeline_versions == current_extraction_pipeline_versions()
    await service.answer(run.id, before.questions[0].id, answer(before.questions[0]))
    await worker.execute(run.id)
    historical: ClarificationView = await service.get(run.id)
    completed: ExtractionView = await resources.view(run.id)
    assert completed.status == RunStatus.COMPLETED
    assert len(historical.decisions) == 1
    assert historical.questions[0].status == "answered"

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
    resources.documents = await restored.get(DocumentService)
    service = await restored.get(ClarificationService)
    worker = await restored.get(ExtractionWorker)
    assert await service.get(run.id) == historical
    fresh: ExtractionView = await resources.start([version.version_id])
    await worker.execute(fresh.id)
    current: ClarificationView = await service.get(fresh.id)
    assert (await resources.view(fresh.id)).status == RunStatus.COMPLETED
    assert len(current.questions) == 1
    assert current.questions[0].status == "answered"
    assert current.questions[0].id == historical.questions[0].id
    assert current.decisions == historical.decisions
    assert await service.get(run.id) == historical
    assert await resources.view(run.id) == completed
