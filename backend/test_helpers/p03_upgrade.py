"""Seed with the genuine 0027 application in a separate process, never new stores."""

import asyncio
import inspect
import json
import sys
from pathlib import Path
from typing import Final, Protocol
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel

from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationPayload,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionStart,
    ExtractionView,
)
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.extraction_graph import LangGraphExtraction
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.persistence.extractions.extraction_retry_store import (
    SqlAlchemyExtractionRetryStore,
)
from tools.checkpoint_upgrade.phase import (
    CountingHandler,
    Snapshot,
    SubmittedAnswer,
    apply_answer,
    resources,
    seed,
    snapshot,
)

BASELINE: Final[str] = "04d33f1392cd406a60faad0ee1410c3c7ed11487"


class HistoricalCase(BaseModel):
    start: ExtractionStart
    before: Snapshot
    retry: ExtractionRetry | None = None
    receipt: ExtractionRetryReceipt | None = None
    answer: SubmittedAnswer | None = None


class StructuredInvocation(Protocol):
    async def __call__[T: BaseModel](
        self, model: LangChainStructuredModel, request: StructuredRequest, schema: type[T], /
    ) -> StructuredResponse[T]: ...


async def seed_legacy_evidence_failure(resource: ExtractionResources) -> dict[str, object]:
    version: DocumentVersionView = await upload(resource)
    command: ExtractionStart = ExtractionStart(
        operation_id=uuid4(), version_ids=[version.version_id], answer_history_mode="new"
    )
    run: ExtractionView = await resource.service.start(command)
    original: StructuredInvocation = LangChainStructuredModel.invoke

    async def invalid[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        if schema.__name__ != "ClarificationSet":
            return await original(model, request, schema)
        context: ClarificationPayload = ClarificationPayload.model_validate_json(
            request.messages[1].content
        )
        value: T = schema.model_validate(
            {
                "questions": [
                    {
                        "gap_key": "legacy-failure",
                        "text": "How to recover?",
                        "basis": "Not specified",
                        "dependent_decision": "Failure policy",
                        "blocking": True,
                        "requirement_ids": [context.requirements[0].id],
                        "evidence": [
                            {
                                "fragment_id": context.fragments[0].fragment_id,
                                "quote": "__missing_quote__",
                            }
                        ],
                    }
                ]
            }
        )
        return StructuredResponse(value.model_dump_json(), "stop", parsed=value)

    worker: ExtractionWorker = await resource.container.get(ExtractionWorker)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(LangChainStructuredModel, "invoke", invalid)
        await worker.execute(run.id)
    failed: ExtractionView = await resource.view(run.id)
    assert failed.status == RunStatus.FAILED
    assert failed.error_code == "evidence_invalid"
    assert failed.candidates_saved
    result: dict[str, object] = await snapshot(resource, run.id)
    result["start_command"] = command.model_dump(mode="json")
    return result


async def seed_history(root: Path) -> None:
    cases: dict[str, HistoricalCase] = {}
    resource: ExtractionResources
    async with resources(root) as resource:
        for scenario in ("A", "B", "D", "E", "R", "F"):
            CountingHandler.scenario = scenario
            raw: dict[str, object] = (
                await seed_legacy_evidence_failure(resource)
                if scenario == "F"
                else await seed(resource, "A" if scenario == "R" else scenario)
            )
            before: Snapshot = Snapshot.model_validate(raw)
            run_id: UUID = before.extraction.id
            submitted: SubmittedAnswer | None = None
            retry_command: ExtractionRetry | None = None
            receipt: ExtractionRetryReceipt | None = None
            if scenario == "B":
                submitted = await apply_answer(resource, "B", run_id)
            if scenario == "R":
                store: ExtractionStore
                async with resource.stores.open() as store:
                    await store.set_status(run_id, RunStatus.FAILED, "unavailable")
                retry_command = ExtractionRetry(
                    operation_id=uuid4(), expected_requests=before.extraction.requests
                )
                retry_service: ExtractionRetryService = await resource.container.get(
                    ExtractionRetryService
                )
                receipt = await retry_service.retry(run_id, retry_command)
                assert await retry_service.retry(run_id, retry_command) == receipt
            cases[scenario] = HistoricalCase(
                start=ExtractionStart.model_validate(raw["start_command"]),
                before=Snapshot.model_validate(await snapshot(resource, run_id)),
                retry=retry_command,
                receipt=receipt,
                answer=submitted,
            )
    provenance: dict[str, str] = {
        "graph": inspect.getfile(LangGraphExtraction),
        "retry_store": inspect.getfile(SqlAlchemyExtractionRetryStore),
    }
    assert all(Path(path).is_relative_to(Path.cwd()) for path in provenance.values())
    (root / "provenance.json").write_text(json.dumps(provenance), encoding="utf-8")
    (root / "history.json").write_text(
        json.dumps({key: value.model_dump(mode="json") for key, value in cases.items()}),
        encoding="utf-8",
    )


if __name__ == "__main__":
    asyncio.run(seed_history(Path(sys.argv[1])))
