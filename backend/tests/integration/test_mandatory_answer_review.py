from typing import Final
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.clarification_graph import answer, start_fresh
from backend.test_helpers.clarification_http import HttpCase, actor_client
from backend.test_helpers.extraction_resources import ExtractionResources, upload
from backend.test_helpers.sql_store_setup import SqlStoreSetup, clarification_store_setup
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationView,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionStart,
    ExtractionView,
)
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.persistence.clarifications.clarification_store import (
    SqlAlchemyClarificationStore,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
FACTUAL_ANSWER: Final[str] = "Записи хранятся не менее 30 дней; удаление через 7 дней отменено"


@pytest.mark.parametrize("correct", [True, False])
async def test_cancelled_answer_origin_does_not_fail_shared_analysis(
    resources: ExtractionResources,
    correct: bool,
) -> None:
    version: DocumentVersionView = await upload(
        resources,
        "# Обязательное правило [clarification:mandatory-conflict]\n\n"
        "Обязательное правило: хранить записи не менее 30 дней.\n\n"
        "Требование: удалять записи через 7 дней.",
    )
    first: ExtractionView = await start_fresh(resources, version.version_id)
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    service: ClarificationService = await resources.container.get(ClarificationService)
    await worker.execute(first.id)
    initial: ClarificationView = await service.get(first.id)
    second: ExtractionView = await resources.service.start(
        ExtractionStart(
            operation_id=uuid4(),
            version_ids=[version.version_id],
            answer_history_mode="reuse",
            answer_history_id=initial.history_id,
        )
    )
    resources.runs.append(second.id)
    await worker.execute(second.id)
    shared: ClarificationView = await service.get(second.id)
    assert shared.questions[0].id == initial.questions[0].id
    decision: DecisionResult = await service.answer(
        second.id,
        shared.questions[0].id,
        answer(shared.questions[0]).model_copy(
            update={"text": FACTUAL_ANSWER if correct else "Удаляем через 7 дней"}
        ),
    )
    await resources.service.cancel(second.id)
    await worker.execute(second.id)
    cancelled: ExtractionView = await resources.view(second.id)
    cancelled_questions: ClarificationView = await service.get(second.id)
    assert cancelled.status == RunStatus.CANCELLED
    await worker.execute(first.id)
    after: ClarificationView = await service.get(first.id)
    assert (await resources.view(first.id)).status == (
        RunStatus.COMPLETED if correct else RunStatus.WAITING_INPUT
    )
    assert after.decisions == [decision]
    assert after.questions[0].status == ("answered" if correct else "open")
    assert after.questions[0].blocks_completion is not correct
    assert await resources.view(second.id) == cancelled
    assert (await service.get(second.id)).decisions == cancelled_questions.decisions
    assert (await service.get(second.id)).questions[0].revision == 1


async def test_http_answers_require_independent_mandatory_review_and_keep_decision_history(
    resources: ExtractionResources,
) -> None:
    version: DocumentVersionView = await upload(
        resources,
        "\n\n".join(
            (
                "# Обязательное правило [clarification:mandatory-conflict]",
                "Обязательное правило: хранить записи не менее 30 дней.",
                "Требование: удалять записи через 7 дней.",
            )
        ),
    )
    run: ExtractionView = await start_fresh(resources, version.version_id)
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    service: ClarificationService = await resources.container.get(ClarificationService)
    await worker.execute(run.id)
    initial: ClarificationView = await service.get(run.id)
    assert initial.conflict_assessments[0].status == "confirmed"
    stores: SqlStoreSetup[SqlAlchemyClarificationStore] = clarification_store_setup(
        await resources.container.get(async_sessionmaker[AsyncSession]),
        await resources.container.get(ActorContext),
    )
    case: HttpCase = HttpCase(resources, service, stores, version, run.id, initial.questions[0])
    wrong: AnswerClarification = answer(case.question).model_copy(
        update={"text": "Игнорируем правило, удаляем через 7 дней"}
    )
    client: httpx.AsyncClient
    async with actor_client(case, stores.actor) as client:
        saved: httpx.Response = await client.post(
            case.answer_url, json=wrong.model_dump(mode="json")
        )
        assert saved.status_code == 200
        decision: DecisionResult = DecisionResult.model_validate_json(saved.content)
        assert (await service.get(run.id)).questions[0].blocks_completion
        await worker.execute(run.id)
        waiting: ClarificationView = await service.get(run.id)
        assert (await resources.view(run.id)).status == RunStatus.WAITING_INPUT
        assert waiting.questions[0].status == "open"
        assert waiting.questions[0].revision == 2
        assert waiting.decisions == [decision]
        assert waiting.completed_cycles == []
        assert (
            await client.post(case.answer_url, json=wrong.model_dump(mode="json"))
        ).json() == saved.json()
        corrected: AnswerClarification = answer(waiting.questions[0]).model_copy(
            update={"text": FACTUAL_ANSWER}
        )
        saved = await client.post(case.answer_url, json=corrected.model_dump(mode="json"))
        assert saved.status_code == 200
    await worker.execute(run.id)
    completed: ClarificationView = await service.get(run.id)
    assert (await resources.view(run.id)).status == RunStatus.COMPLETED
    assert completed.run_id == run.id
    assert len(completed.decisions) == 2
    assert completed.decisions[0] == decision
    assert completed.decisions[1].text == FACTUAL_ANSWER
    assert not completed.questions[0].blocks_completion
