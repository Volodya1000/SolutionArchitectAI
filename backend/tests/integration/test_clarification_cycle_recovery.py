import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final
from uuid import UUID, uuid4

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from pydantic import BaseModel

from backend.test_helpers.clarification_graph import (
    DOCUMENT,
    answer,
    install_questions,
    start_fresh,
)
from backend.test_helpers.evidence_recovery import EvidenceModelInvocation
from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.internal.models.decision_review_selection import (
    DecisionChecks,
    DecisionReviewSelection,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ClassifiedInventory,
    ExtractiveInventory,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    ClarificationWorkflow,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    DecisionResult,
    ResolveAssumption,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryAvailability,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    QuestionReviewSelection,
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.extraction_graph import LangGraphExtraction
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass(frozen=True)
class CycleCase:
    resources: ExtractionResources
    run_id: UUID
    worker: ExtractionWorker
    service: ClarificationService
    graph: LangGraphExtraction
    workflow: ClarificationWorkflow
    decision: DecisionResult
    requests: int

    async def reject(self) -> None:
        await self.service.resolve(
            self.decision.decision_id,
            ResolveAssumption(
                operation_id=uuid4(),
                expected_revision=1,
                resolution="reject",
                reason="Заказчик отклонил исходное допущение",
            ),
        )


@pytest.fixture(name="cycle_case")
async def cycle_case_fixture(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> CycleCase:
    await install_questions(resources, monkeypatch, count=1)
    version: DocumentVersionView = await upload(resources, DOCUMENT)
    run: ExtractionView = await start_fresh(resources, version.version_id)
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    await worker.execute(run.id)
    service: ClarificationService = await resources.container.get(ClarificationService)
    view: ClarificationView = await service.get(run.id)
    decision: DecisionResult = await service.answer(
        run.id, view.questions[0].id, answer(view.questions[0], assumption=True)
    )
    graph: object = worker.workflow.extraction_graph
    assert isinstance(graph, LangGraphExtraction)
    assert graph.clarification_workflow is not None
    return CycleCase(
        resources,
        run.id,
        worker,
        service,
        graph,
        graph.clarification_workflow,
        decision,
        (await resources.view(run.id)).requests,
    )


async def assert_new_cycle_waits_and_completes(case: CycleCase) -> None:
    await case.worker.execute(case.run_id)
    waiting: ClarificationView = await case.service.get(case.run_id)
    assert waiting.cycle == 1
    assert waiting.questions[0].revision == 2
    assert waiting.questions[0].status == "open"
    assert waiting.decisions[0].resolution == "rejected"
    assert (await case.resources.view(case.run_id)).status == RunStatus.WAITING_INPUT
    assert (await case.resources.view(case.run_id)).requests == case.requests
    await case.service.answer(case.run_id, waiting.questions[0].id, answer(waiting.questions[0]))
    await case.worker.execute(case.run_id)
    completed: ClarificationView = await case.service.get(case.run_id)
    assert (await case.resources.view(case.run_id)).status == RunStatus.COMPLETED
    assert [cycle.cycle for cycle in completed.completed_cycles] == [0, 1]
    assert not completed.resume_pending
    assert (await case.resources.view(case.run_id)).requests == case.requests


async def test_rejection_supersedes_old_complete_checkpoint_after_sql_commit(
    cycle_case: CycleCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    original: Callable[[UUID, int], Awaitable[None]] = cycle_case.workflow.complete

    async def lose_completion_checkpoint(run_id: UUID, expected_cycle: int) -> None:
        await original(run_id, expected_cycle)
        raise StorageUnavailable("checkpoint_unavailable")

    monkeypatch.setattr(cycle_case.workflow, "complete", lose_completion_checkpoint)
    await cycle_case.worker.execute(cycle_case.run_id)
    assert (await cycle_case.resources.view(cycle_case.run_id)).status == RunStatus.COMPLETED
    assert [
        cycle.cycle for cycle in (await cycle_case.service.get(cycle_case.run_id)).completed_cycles
    ] == [0]
    await cycle_case.reject()
    monkeypatch.setattr(cycle_case.workflow, "complete", original)
    checkpointer: object = cycle_case.graph.state_graph.checkpointer
    assert isinstance(checkpointer, AsyncPostgresSaver)
    cycle_case.worker.workflow.extraction_graph = LangGraphExtraction(
        cycle_case.graph.extraction_steps, checkpointer, cycle_case.workflow
    )
    await assert_new_cycle_waits_and_completes(cycle_case)


async def test_rejection_racing_inflight_old_completion_cannot_complete_or_fail_new_cycle(
    cycle_case: CycleCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Persist cycle zero in SQL while leaving COMPLETE as the pending checkpoint node.
    original: Callable[[UUID, int], Awaitable[None]] = cycle_case.workflow.complete
    await original(cycle_case.run_id, 0)
    entered: asyncio.Event = asyncio.Event()
    release: asyncio.Event = asyncio.Event()

    async def pause_before_old_completion(run_id: UUID, expected_cycle: int) -> None:
        entered.set()
        await release.wait()
        await original(run_id, expected_cycle)

    monkeypatch.setattr(cycle_case.workflow, "complete", pause_before_old_completion)
    completion: asyncio.Task[None] = asyncio.create_task(
        cycle_case.worker.execute(cycle_case.run_id)
    )
    try:
        async with asyncio.timeout(10):
            await entered.wait()
            await cycle_case.reject()
            release.set()
            await completion
    finally:
        release.set()
        await asyncio.gather(completion, return_exceptions=True)
    interrupted: ClarificationView = await cycle_case.service.get(cycle_case.run_id)
    assert (await cycle_case.resources.view(cycle_case.run_id)).status == RunStatus.WAITING_INPUT
    assert interrupted.resume_pending
    assert interrupted.cycle == 1
    assert [cycle.cycle for cycle in interrupted.completed_cycles] == [0]
    monkeypatch.setattr(cycle_case.workflow, "complete", original)
    await assert_new_cycle_waits_and_completes(cycle_case)


async def test_obsolete_sql_completion_cannot_complete_answered_reopened_cycle(
    cycle_case: CycleCase,
) -> None:
    await cycle_case.workflow.complete(cycle_case.run_id, 0)
    await cycle_case.reject()
    reopened: ClarificationView = await cycle_case.service.get(cycle_case.run_id)
    await cycle_case.service.answer(
        cycle_case.run_id, reopened.questions[0].id, answer(reopened.questions[0])
    )
    before: ClarificationView = await cycle_case.service.get(cycle_case.run_id)
    extraction: ExtractionView = await cycle_case.resources.view(cycle_case.run_id)
    await cycle_case.workflow.complete(cycle_case.run_id, 0)
    assert await cycle_case.service.get(cycle_case.run_id) == before
    assert await cycle_case.resources.view(cycle_case.run_id) == extraction
    assert extraction.status == RunStatus.WAITING_INPUT
    assert [cycle.cycle for cycle in before.completed_cycles] == [0]
    await cycle_case.worker.execute(cycle_case.run_id)
    completed: ClarificationView = await cycle_case.service.get(cycle_case.run_id)
    assert [cycle.cycle for cycle in completed.completed_cycles] == [0, 1]
    assert (await cycle_case.resources.view(cycle_case.run_id)).status == RunStatus.COMPLETED
    assert (await cycle_case.resources.view(cycle_case.run_id)).requests == cycle_case.requests


async def test_obsolete_cycle_completion_does_not_revalidate_source(
    cycle_case: CycleCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    await cycle_case.workflow.complete(cycle_case.run_id, 0)
    await cycle_case.reject()
    before: ClarificationView = await cycle_case.service.get(cycle_case.run_id)

    async def forbidden_read(_version_id: UUID) -> bytes:
        raise AssertionError("Obsolete completion must stop before source access")

    monkeypatch.setattr(cycle_case.workflow.documents_service, "read", forbidden_read)
    await cycle_case.workflow.complete(cycle_case.run_id, 0)
    assert await cycle_case.service.get(cycle_case.run_id) == before
    assert (await cycle_case.resources.view(cycle_case.run_id)).status == RunStatus.WAITING_INPUT


async def test_worker_recovery_requeues_waiting_answer_through_clarification_store(
    cycle_case: CycleCase,
) -> None:
    assert cycle_case.worker.workflow.clarification_store_context is not None
    view: ClarificationView = await cycle_case.service.get(cycle_case.run_id)
    store: ClarificationStore
    async with cycle_case.worker.workflow.clarification_store_context.open() as store:
        await store.acknowledge(cycle_case.run_id, view.resume_version)
    assert not (await cycle_case.service.get(cycle_case.run_id)).resume_pending

    group: asyncio.TaskGroup
    async with asyncio.TaskGroup() as group:
        await cycle_case.worker.poll(group)
    assert cycle_case.worker.recovered
    assert (await cycle_case.resources.view(cycle_case.run_id)).status == RunStatus.COMPLETED
    assert (await cycle_case.resources.view(cycle_case.run_id)).requests == cycle_case.requests
    assert not cycle_case.worker.active


async def test_scheduler_resumes_closed_blockers_without_local_resume_marker(
    cycle_case: CycleCase,
) -> None:
    assert cycle_case.worker.workflow.clarification_store_context is not None
    view: ClarificationView = await cycle_case.service.get(cycle_case.run_id)
    clarification_store: ClarificationStore
    async with cycle_case.worker.workflow.clarification_store_context.open() as clarification_store:
        await clarification_store.acknowledge(cycle_case.run_id, view.resume_version)
    assert not (await cycle_case.service.get(cycle_case.run_id)).resume_pending
    extraction_store: ExtractionStore
    async with cycle_case.resources.stores.open() as extraction_store:
        assert cycle_case.run_id in {item.id for item in await extraction_store.pending()}
    await cycle_case.worker.execute(cycle_case.run_id)
    assert (await cycle_case.resources.view(cycle_case.run_id)).status == RunStatus.COMPLETED
    assert (await cycle_case.resources.view(cycle_case.run_id)).requests == cycle_case.requests
    async with cycle_case.resources.stores.open() as extraction_store:
        assert cycle_case.run_id not in {item.id for item in await extraction_store.pending()}


def invalid_review_value[T: BaseModel](schema: type[T]) -> T | None:
    if issubclass(schema, DecisionChecks):
        return schema.model_validate(
            {
                "checks": [
                    {
                        "outcome": "answered",
                        "reason": "Проверка источника",
                        "evidence_fragment_ids": ["unknown"],
                    }
                ]
            }
        )
    if issubclass(schema, DecisionReviewSelection):
        selection: T = schema.model_validate(
            {
                "resolved": True,
                "reason": "Проверка источника",
                "evidence_fragment_ids": ["unknown"],
                "answer_decision_ids": [],
                "decisions": [],
                **({"needs": []} if "needs" in schema.model_json_schema()["properties"] else {}),
            }
        )
        return selection
    if issubclass(schema, (SourceReviewVerdict, QuestionReviewSelection)):
        value: T = schema.model_validate(
            {
                "resolved": False,
                "relevance": "business_decision",
                "blocking_justified": True,
                "reason": "Проверка источника",
                **(
                    {"evidence_fragment_ids": ["unknown"]}
                    if issubclass(schema, QuestionReviewSelection)
                    else {
                        "evidence": [{"fragment_id": "unknown", "quote": "Неподтверждённая цитата"}]
                    }
                ),
            }
        )
        return value
    return None


async def test_evidence_retry_after_answer_review_preserves_answer_question_and_sources(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    original: EvidenceModelInvocation = LangChainStructuredModel.invoke
    available: bool = False
    extraction_calls: int = 0

    async def controlled[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        nonlocal extraction_calls
        if issubclass(schema, (RequirementsExtraction, ExtractiveInventory, ClassifiedInventory)):
            extraction_calls += 1
        invalid: T | None = invalid_review_value(schema) if not available else None
        if invalid is not None:
            return StructuredResponse(invalid.model_dump_json(), "stop", parsed=invalid)
        return await original(model, request, schema)

    monkeypatch.setattr(LangChainStructuredModel, "invoke", controlled)
    version: DocumentVersionView = await upload(
        resources,
        "\n\n".join(
            (
                "[clarification:mandatory-conflict]",
                "Обязательное хранение 30 дней.",
                "Удаление через 7 дней.",
            )
        ),
    )
    run: ExtractionView = await resources.start([version.version_id])
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    service: ClarificationService = await resources.container.get(ClarificationService)
    await worker.execute(run.id)
    before: ClarificationView = await service.get(run.id)
    assert len(before.questions) == 1
    assert before.questions[0].mandatory_conflict is not None
    await service.answer(run.id, before.questions[0].id, answer(before.questions[0]))
    await worker.execute(run.id)
    failed: ExtractionView = await resources.view(run.id)
    assert failed.status == RunStatus.FAILED
    assert failed.error_code == "evidence_invalid"
    before = await service.get(run.id)
    assert before.decisions[0].text == "Сохранить условие архитектора"
    retry: ExtractionRetryService = await resources.container.get(ExtractionRetryService)
    admission: ExtractionRetryAvailability = await retry.availability(run.id)
    assert admission.failure is not None
    assert admission.failure.stage == "source_review"
    assert admission.failure.source.fragment_id == "unknown"
    assert admission.failure.source.quote == ""
    assert admission.failure.matching_sources == []
    await retry.retry(
        run.id, ExtractionRetry(operation_id=uuid4(), expected_requests=failed.requests)
    )
    available = True
    await worker.execute(run.id)
    after: ClarificationView = await service.get(run.id)
    assert before.cycle == 0
    assert after.cycle == 1
    assert after.decisions == before.decisions
    assert [question.id for question in after.questions] == [
        question.id for question in before.questions
    ]
    assert after.questions[0].sources == before.questions[0].sources
    assert after.questions[0].revision == before.questions[0].revision + 1
    assert after.questions[0].blocks_completion
    assert (await resources.view(run.id)).status == RunStatus.WAITING_INPUT
    assert (await resources.view(run.id)).requirements == failed.requirements
    assert extraction_calls == 1
