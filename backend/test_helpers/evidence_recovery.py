from dataclasses import dataclass
from typing import Protocol

import pytest
from pydantic import BaseModel

from backend.test_helpers.extraction_resources import ExtractionResources, upload
from backend.test_helpers.legacy_extraction_contract import pin_quote_contract
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationPayload,
    ContextSource,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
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
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker


@dataclass
class EvidenceModelControl:
    available: bool = False
    extraction_calls: int = 0
    question_calls: int = 0


@dataclass(frozen=True)
class EvidenceRecoveryCase:
    failed: ExtractionView
    parts: list[PartResult]
    model: EvidenceModelControl


class EvidenceModelInvocation(Protocol):
    async def __call__[T: BaseModel](
        self, model: LangChainStructuredModel, request: StructuredRequest, schema: type[T], /
    ) -> StructuredResponse[T]: ...


async def fail_adjacent_quote(
    resources: ExtractionResources, monkeypatch: pytest.MonkeyPatch
) -> EvidenceRecoveryCase:
    pin_quote_contract(monkeypatch)
    original: EvidenceModelInvocation = LangChainStructuredModel.invoke
    control: EvidenceModelControl = EvidenceModelControl()

    async def controlled[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        if issubclass(schema, RequirementsExtraction):
            control.extraction_calls += 1
        if schema.__name__ != "ClarificationSet":
            return await original(model, request, schema)
        control.question_calls += 1
        context: ClarificationPayload = ClarificationPayload.model_validate_json(
            request.messages[1].content
        )
        source: ContextSource = context.fragments[-1]
        wrong: ContextSource = context.fragments[-2]
        value: T = schema.model_validate(
            {
                "questions": [
                    {
                        "gap_key": "failure-policy",
                        "text": "Как обрабатывать отказ сохранения?",
                        "basis": "Не указано поведение после отказа",
                        "dependent_decision": "Политика обработки отказа",
                        "blocking": True,
                        "requirement_ids": [context.requirements[0].id],
                        "evidence": [
                            {
                                "fragment_id": source.fragment_id
                                if control.available
                                else wrong.fragment_id,
                                "quote": source.text,
                            }
                        ],
                    }
                ]
            }
        )
        return StructuredResponse(value.model_dump_json(), "stop", parsed=value)

    monkeypatch.setattr(LangChainStructuredModel, "invoke", controlled)
    version: DocumentVersionView = await upload(
        resources,
        "# Reporting\n\nThe system shall retain reports.\n\nRecord a write failure.",
    )
    run: ExtractionView = await resources.start([version.version_id])
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    await worker.execute(run.id)
    failed: ExtractionView = await resources.view(run.id)
    assert failed.status == RunStatus.FAILED, failed.error_code
    assert failed.error_code == "evidence_invalid"
    assert failed.candidates_saved
    assert failed.progress.completed_parts == failed.progress.total_parts == 1
    assert control.extraction_calls == 1
    assert control.question_calls == 2
    store: ExtractionStore
    async with resources.stores.open() as store:
        parts: list[PartResult] = await store.parts(run.id)
    return EvidenceRecoveryCase(failed, parts, control)
