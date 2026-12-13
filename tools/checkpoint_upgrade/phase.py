"""One version-local phase. The driver translates imports for the historical checkout."""

import argparse
import asyncio
import inspect
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import ClassVar, Final, TypedDict
from uuid import UUID, uuid4

from dishka import AsyncContainer, make_async_container
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import StateSnapshot
from pydantic import BaseModel, TypeAdapter
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.clarification_graph import answer
from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.internal.workflows.extraction.policy import ExtractionState
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationView,
    DecisionResult,
    ResolveAssumption,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionStart,
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    SourceReviewWindowResult,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionGraph,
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
from solution_architect_ai.config.models import (
    GitSettings,
    LLMSettings,
    RetryConfig,
    StorageSettings,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.extraction_graph import LangGraphExtraction
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from tools.fake_llm.server import Handler, document_fragments, request_payloads

SCENARIOS: Final[tuple[str, ...]] = ("A", "B", "C", "D", "E")


class ModelCall(TypedDict):
    scenario: str
    kind: str
    source_text: list[str]


class CheckpointValues(BaseModel):
    run_id: str
    index: int
    cycle: int = 0
    clarification_only: bool = False


class Checkpoint(BaseModel):
    values: CheckpointValues
    next: list[str]
    thread_id: str
    interrupts: list[object]


class Snapshot(BaseModel):
    extraction_json: str
    extraction: ExtractionView
    clarification: ClarificationView
    checkpoint: Checkpoint
    parts: list[tuple[str, str]]
    review_steps: list[tuple[str, str]]
    revisions: int
    active_seconds: float
    active_started: str


class SubmittedAnswer(BaseModel):
    command: AnswerClarification
    decision: DecisionResult
    clarification: ClarificationView


class ResumeEvidence(BaseModel):
    operation_id: UUID
    before: Snapshot
    after: Snapshot
    calls: list[ModelCall]
    submitted_answer: SubmittedAnswer | None


class CountingHandler(Handler):
    calls: ClassVar[list[ModelCall]] = []
    scenario: ClassVar[str] = ""

    def structured(self, body: dict[str, object], prompt: str) -> None:
        kind: str = next(
            (str(item["role"]) for item in request_payloads(body) if "role" in item), "extraction"
        )
        self.calls.append(
            {
                "scenario": self.scenario,
                "kind": kind,
                "source_text": [item["text"] for item in document_fragments(body)],
            }
        )
        super().structured(body, prompt)


@asynccontextmanager
async def model_server(port: int) -> AsyncGenerator[int]:
    server: ThreadingHTTPServer = ThreadingHTTPServer(("127.0.0.1", port), CountingHandler)
    thread: Thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        await asyncio.to_thread(server.shutdown)
        await asyncio.to_thread(thread.join)
        server.server_close()


@asynccontextmanager
async def resources(root: Path, port: int) -> AsyncGenerator[ExtractionResources]:
    settings: Settings = Settings(
        config_root=root,
        mode="test",
        llm=LLMSettings(
            base_url=f"http://127.0.0.1:{port}/v1",
            model="fake-chat",
            context_window=16000,
            output_limit=2048,
            approximate_chars_per_token=1,
            retry=RetryConfig(
                max_total_requests=128, deadline_seconds=120, request_timeout_seconds=30
            ),
        ),
        storage=StorageSettings(root=root / "files"),
        git=GitSettings(root=root / "git"),
    )
    container: AsyncContainer = make_async_container(
        AppProvider(), DocumentProvider(), ExtractionProvider(), context={Settings: settings}
    )
    try:
        yield ExtractionResources(
            container,
            settings,
            await container.get(DocumentService),
            await container.get(StoreContext[ExtractionStore]),
            await container.get(RequirementsExtractionService),
            [],
        )
    finally:
        await container.close()


async def snapshot(resource: ExtractionResources, run_id: UUID) -> dict[str, object]:
    graph: ExtractionGraph = await resource.container.get(ExtractionGraph)
    assert isinstance(graph, LangGraphExtraction)
    config: RunnableConfig = {"configurable": {"thread_id": str(run_id)}}
    state: object = await graph.state_graph.aget_state(config)
    assert isinstance(state, StateSnapshot)
    assert isinstance(graph.state_graph.checkpointer, AsyncPostgresSaver)
    service: ClarificationService = await resource.container.get(ClarificationService)
    clarification: ClarificationView = await service.get(run_id)
    sessions: async_sessionmaker[AsyncSession] = await resource.container.get(
        async_sessionmaker[AsyncSession]
    )
    session: AsyncSession
    async with sessions() as session:
        extraction_json: str | None = await session.scalar(
            text("SELECT snapshot_json FROM requirements_extractions WHERE id=:run"),
            {"run": run_id},
        )
        assert extraction_json is not None
        parts: list[Row[tuple[str, str]]] = list(
            (
                await session.execute(
                    text(
                        "SELECT part_id, result_json FROM requirements_extraction_parts WHERE run_id=:run ORDER BY part_id"
                    ),
                    {"run": run_id},
                )
            ).all()
        )
        timing: Row[tuple[float, object]] = (
            await session.execute(
                text(
                    "SELECT active_seconds, active_started FROM clarification_runs WHERE run_id=:run"
                ),
                {"run": run_id},
            )
        ).one()
        reviews: list[Row[tuple[str, str]]] = list(
            (
                await session.execute(
                    text(
                        "SELECT step_key, result_json FROM clarification_review_steps WHERE run_id=:run ORDER BY step_key"
                    ),
                    {"run": run_id},
                )
            ).all()
        )
        revisions: int = int(
            (
                await session.execute(
                    text(
                        "SELECT count(*) FROM clarification_question_revisions WHERE question_id IN (SELECT question_id FROM clarification_question_links WHERE run_id=:run)"
                    ),
                    {"run": run_id},
                )
            ).scalar_one()
        )
    return {
        "extraction_json": extraction_json,
        "extraction": (await resource.view(run_id)).model_dump(mode="json"),
        "clarification": clarification.model_dump(mode="json"),
        "checkpoint": {
            "values": state.values,
            "next": list(state.next),
            "thread_id": state.config["configurable"]["thread_id"],
            "interrupts": [item.value for task in state.tasks for item in task.interrupts],
        },
        "parts": [list(item) for item in parts],
        "review_steps": [list(item) for item in reviews],
        "revisions": revisions,
        "active_seconds": timing.active_seconds,
        "active_started": str(timing.active_started),
    }


def document(scenario: str) -> str:
    if scenario == "A":
        return "\n\n".join(
            f"## Requirement {index}\nSystem must retain record {index}. "
            + "Deterministic source material. " * 10
            for index in range(3)
        )
    if scenario == "C":
        return "# Rules\n\n[clarification:mandatory-conflict]\n\n\u0417\u0430\u043f\u0438\u0441\u0438 хранятся не менее 30 дней.\n\n\u0423д\u0430лять записи через 7 дней."
    return "# Requirements\n\nSystem must store reports." + (
        " [clarification:one]" if scenario in {"B", "E"} else ""
    )


async def seed(resource: ExtractionResources, scenario: str) -> dict[str, object]:
    version: DocumentVersionView = await upload(resource, document(scenario))
    command: ExtractionStart = ExtractionStart(
        operation_id=uuid4(), version_ids=[version.version_id], answer_history_mode="new"
    )
    run: ExtractionView = await resource.service.start(command)
    worker: ExtractionWorker = await resource.container.get(ExtractionWorker)
    graph: ExtractionGraph = await resource.container.get(ExtractionGraph)
    assert isinstance(graph, LangGraphExtraction)
    if scenario == "A":
        await resource.running(run.id)
        await graph.state_graph.ainvoke(
            ExtractionState(str(run.id), 0),
            {"configurable": {"thread_id": str(run.id)}, "recursion_limit": 1024},
            interrupt_after=["extract"],
        )
        graph.extraction_steps.release_context(run.id)
    else:
        await worker.execute(run.id)
    service: ClarificationService = await resource.container.get(ClarificationService)
    if scenario == "E":
        view: ClarificationView = await service.get(run.id)
        decision: DecisionResult = await service.answer(
            run.id, view.questions[0].id, answer(view.questions[0], assumption=True)
        )
        await worker.execute(run.id)
        await service.resolve(
            decision.decision_id,
            ResolveAssumption(
                operation_id=uuid4(),
                expected_revision=1,
                resolution="reject",
                reason="Upgrade scenario requires next cycle",
            ),
        )
    result: dict[str, object] = await snapshot(resource, run.id)
    result["start_command"] = command.model_dump(mode="json")
    return result


def verify_upgrade(
    scenario: str, old: Snapshot, new: Snapshot, submitted: SubmittedAnswer | None
) -> None:
    assert old.extraction.id == new.extraction.id
    assert str(new.extraction.id) == new.checkpoint.thread_id
    assert new.checkpoint.values.run_id == new.checkpoint.thread_id
    assert old.extraction.version_ids == new.extraction.version_ids
    assert set(old.parts) <= set(new.parts)
    assert set(old.review_steps) <= set(new.review_steps)
    assert new.extraction.progress.completed_parts == new.extraction.progress.total_parts
    assert new.active_started == "None"
    # Monotonic durable accounting and a deadline bound; exact elapsed time is not proven.
    assert old.active_seconds <= new.active_seconds < 120
    assert new.extraction.requests <= new.extraction.model_profile.retry.max_total_requests
    assert new.extraction.requests >= old.extraction.requests
    if scenario != "A":
        assert [(item.id, item.sources) for item in old.extraction.requirements] == [
            (item.id, item.sources) for item in new.extraction.requirements
        ]
    calls: list[ModelCall] = [
        item for item in CountingHandler.calls if item["scenario"] == scenario
    ]
    assert new.extraction.requests == old.extraction.requests + len(calls)
    assert new.extraction.network_failures == old.extraction.network_failures == 0
    assert new.extraction.corrections == old.extraction.corrections == 0
    if scenario == "A":
        assert len(old.parts) == 1 < old.extraction.progress.total_parts
        assert old.checkpoint.next == ["extract"]
        assert (
            len([item for item in calls if item["kind"] == "extraction"])
            == new.extraction.progress.total_parts - 1
        )
        verify_historical_requirements(old, new)
    elif scenario == "C":
        verify_mandatory_review(old, new, calls)
    else:
        assert not calls
        assert old.extraction.requests == new.extraction.requests
    verify_human_state(scenario, old, new)
    verify_submitted_answer(scenario, old, new, submitted)


def verify_historical_requirements(old: Snapshot, new: Snapshot) -> None:
    historical: list[RequirementView] = [
        requirement
        for _part_id, payload in old.parts
        for requirement in PartResult.model_validate_json(payload).requirements
    ]
    assert historical
    final: dict[UUID, RequirementView] = {item.id: item for item in new.extraction.requirements}
    assert len(final) == len(new.extraction.requirements)
    for requirement in historical:
        assert final.get(requirement.id) == requirement


def verify_mandatory_review(old: Snapshot, new: Snapshot, calls: list[ModelCall]) -> None:
    assert [call["kind"] for call in calls] == ["clarification_review"]
    assert all(
        source.quote in calls[0]["source_text"] for source in old.clarification.questions[0].sources
    )
    assert len(old.clarification.conflict_assessments) == 1
    assert old.clarification.conflict_assessments[0].status == "confirmed"
    assert old.clarification.conflict_assessments[0].sources
    assert new.clarification.conflict_assessments == old.clarification.conflict_assessments
    added: set[tuple[str, str]] = set(new.review_steps) - set(old.review_steps)
    assert len(added) == 1
    review: SourceReviewWindowResult = SourceReviewWindowResult.model_validate_json(
        next(iter(added))[1]
    )
    assert review.model_requests == 1
    assert not review.verdict.resolved
    assert review.verdict.evidence == []
    assert review.verdict.answer_decision_ids == []
    assert new.clarification.questions[0].id == old.clarification.questions[0].id
    assert new.clarification.questions[0].sources == old.clarification.questions[0].sources
    assert (
        new.clarification.questions[0].mandatory_conflict
        == old.clarification.questions[0].mandatory_conflict
    )
    assert (
        new.clarification.questions[0].revision == old.clarification.questions[0].revision + 1 == 2
    )
    assert new.clarification.questions[0].basis == review.verdict.reason
    assert new.clarification.questions[0].previous_basis == old.clarification.questions[0].basis
    assert not new.clarification.questions[0].mandatory_conflict_resolved
    assert new.clarification.questions[0].status == "open"
    assert len(new.clarification.decisions) == 1
    assert new.clarification.questions[0].blocks_completion
    assert not new.clarification.completed_cycles
    assert new.clarification.cycle == new.checkpoint.values.cycle == 1
    assert new.checkpoint.interrupts


def verify_submitted_answer(
    scenario: str, old: Snapshot, new: Snapshot, submitted: SubmittedAnswer | None
) -> None:
    if scenario not in {"B", "C", "E"}:
        assert submitted is None
        return
    assert submitted is not None
    assert submitted.decision in new.clarification.decisions
    assert submitted.decision.operation_id == submitted.command.operation_id
    assert submitted.decision.question_id == old.clarification.questions[0].id
    assert submitted.decision.question_revision == submitted.command.expected_question_revision
    assert submitted.command.expected_question_revision == old.clarification.questions[0].revision
    assert submitted.decision.kind == submitted.command.kind == "answer"
    assert submitted.decision.text == submitted.command.text
    assert submitted.decision.basis == submitted.command.basis
    assert submitted.decision.source_versions == tuple(submitted.command.source_versions)
    assert submitted.clarification.questions[0].status == "answered"
    assert submitted.clarification.resume_pending
    assert submitted.clarification.cycle == old.clarification.cycle
    assert old.clarification.resume_pending == (scenario == "E")
    assert submitted.clarification.resume_version == old.clarification.resume_version + 1
    assert not new.clarification.resume_pending
    assert (old.clarification.resume_version, new.clarification.resume_version) == {
        "B": (0, 1),
        "C": (0, 2),
        "E": (2, 3),
    }[scenario]


def verify_human_state(scenario: str, old: Snapshot, new: Snapshot) -> None:
    if scenario == "D":
        assert new.clarification == old.clarification
        assert new.revisions == old.revisions
        assert new.parts == old.parts
        assert not new.checkpoint.next
    if scenario in {"B", "E"}:
        assert new.clarification.questions[0].id == old.clarification.questions[0].id
        assert len(new.clarification.decisions) == (2 if scenario == "E" else 1)
        assert not new.clarification.resume_pending
        assert len(new.clarification.completed_cycles) == (2 if scenario == "E" else 1)
    if scenario == "E":
        assert old.clarification.cycle == 1
        assert old.checkpoint.values.cycle == 0
        assert new.clarification.cycle == new.checkpoint.values.cycle == 1
        assert new.clarification.decisions[0] == old.clarification.decisions[0]
        assert new.clarification.completed_cycles[0] == old.clarification.completed_cycles[0]
    if scenario == "B":
        assert old.checkpoint.interrupts
        assert new.clarification.cycle == old.clarification.cycle == 0
        assert new.clarification.questions[0].revision == old.clarification.questions[0].revision


async def apply_answer(
    resource: ExtractionResources, scenario: str, run_id: UUID
) -> SubmittedAnswer | None:
    if scenario not in {"B", "C", "E"}:
        return None
    service: ClarificationService = await resource.container.get(ClarificationService)
    if scenario == "E":
        worker: ExtractionWorker = await resource.container.get(ExtractionWorker)
        await worker.execute(run_id)
        reopened: ClarificationView = await service.get(run_id)
        assert reopened.cycle == 1
        assert reopened.questions[0].revision == 2
    view: ClarificationView = await service.get(run_id)
    command: AnswerClarification = answer(view.questions[0])
    decision: DecisionResult = await service.answer(run_id, view.questions[0].id, command)
    assert await service.answer(run_id, view.questions[0].id, command) == decision
    assert await service.operation(command.operation_id) == decision
    return SubmittedAnswer(
        command=command, decision=decision, clarification=await service.get(run_id)
    )


def _compatible_snapshot(snapshot_value: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = dict(snapshot_value)
    result["extraction"] = ExtractionView.model_validate(snapshot_value["extraction"]).model_dump(
        mode="json", exclude={"configuration_current", "current_pipeline_versions"}
    )
    result["clarification"] = ClarificationView.model_validate(
        snapshot_value["clarification"]
    ).model_dump(mode="json")
    return result


async def resume(
    resource: ExtractionResources, scenario: str, previous: dict[str, object]
) -> dict[str, object]:
    extraction: ExtractionView = ExtractionView.model_validate(previous["extraction"])
    run_id: UUID = extraction.id
    service: ClarificationService = await resource.container.get(ClarificationService)
    worker: ExtractionWorker = await resource.container.get(ExtractionWorker)
    before: dict[str, object] = await snapshot(resource, run_id)
    # Current pipeline metadata is a read projection and legitimately changes
    # across prompt/context releases. Typed validation also supplies newly added
    # optional profile defaults. Persisted JSON and every checkpoint value still
    # compare exactly, before continuation or any new model request.
    assert _compatible_snapshot(before) == _compatible_snapshot(
        {key: value for key, value in previous.items() if key != "start_command"}
    )
    command: ExtractionStart = ExtractionStart.model_validate(previous["start_command"])
    assert (await resource.service.start(command)).id == run_id
    answered: SubmittedAnswer | None = await apply_answer(resource, scenario, run_id)
    await worker.execute(run_id)
    first: dict[str, object] = await snapshot(resource, run_id)
    calls: int = len(CountingHandler.calls)
    await worker.execute(run_id)
    second: dict[str, object] = await snapshot(resource, run_id)
    assert len(CountingHandler.calls) == calls, "Idempotent re-execution made LLM calls"
    assert first["clarification"] == second["clarification"]
    assert ExtractionView.model_validate(first["extraction"]).model_dump(
        exclude={"elapsed_seconds"}
    ) == ExtractionView.model_validate(second["extraction"]).model_dump(exclude={"elapsed_seconds"})
    assert first["parts"] == second["parts"]
    assert first["review_steps"] == second["review_steps"]
    assert first["revisions"] == second["revisions"]
    verify_upgrade(
        scenario, Snapshot.model_validate(previous), Snapshot.model_validate(second), answered
    )
    assert Snapshot.model_validate(second).extraction.status == (
        RunStatus.WAITING_INPUT if scenario == "C" else RunStatus.COMPLETED
    )
    if answered is not None:
        assert (
            await service.answer(run_id, answered.decision.question_id, answered.command)
            == answered.decision
        )
        assert answered.decision in (await service.get(run_id)).decisions
    return {
        "operation_id": str(command.operation_id),
        "before": before,
        "after": second,
        "calls": [item for item in CountingHandler.calls if item["scenario"] == scenario],
        "submitted_answer": answered.model_dump(mode="json") if answered is not None else None,
    }


def summarize(results: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    summary: dict[str, dict[str, object]] = {}
    for scenario, result in results.items():
        evidence: ResumeEvidence = ResumeEvidence.model_validate(result)
        summary[scenario] = {
            "operation_id": str(evidence.operation_id),
            "run_id": str(evidence.after.extraction.id),
            "old_status": evidence.before.extraction.status,
            "new_status": evidence.after.extraction.status,
            "old_requests": evidence.before.extraction.requests,
            "new_requests": evidence.after.extraction.requests,
            "new_http_calls": len(evidence.calls),
            "completed_parts": evidence.after.extraction.progress.completed_parts,
            "resume_version": evidence.after.clarification.resume_version,
            "cycle": evidence.after.clarification.cycle,
            "old_active_seconds": evidence.before.active_seconds,
            "new_active_seconds": evidence.after.active_seconds,
        }
    return summary


async def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("seed", "resume"))
    parser.add_argument("root", type=Path)
    options: argparse.Namespace = parser.parse_args()
    manifest: Path = options.root / "seed.json"
    prior: dict[str, dict[str, object]] = (
        json.loads(await asyncio.to_thread(manifest.read_text)) if options.phase == "resume" else {}
    )
    results: dict[str, dict[str, object]] = {}
    resource: ExtractionResources
    port: int
    async with model_server(55440) as port, resources(options.root, port) as resource:
        for scenario in SCENARIOS:
            CountingHandler.scenario = scenario
            results[scenario] = (
                await seed(resource, scenario)
                if options.phase == "seed"
                else await resume(resource, scenario, prior[scenario])
            )
    if options.phase == "resume":
        (options.root / "summary.json").write_text(
            json.dumps(summarize(results), indent=2), encoding="utf-8"
        )
        historical: list[ModelCall] = TypeAdapter(list[ModelCall]).validate_json(
            await asyncio.to_thread((options.root / "seed-calls.json").read_bytes)
        )
        extracted: list[ModelCall] = [
            call for call in historical if call["scenario"] == "A" and call["kind"] == "extraction"
        ]
        assert len(extracted) == 1
        assert extracted[0]["source_text"] not in [
            call["source_text"]
            for call in CountingHandler.calls
            if call["scenario"] == "A" and call["kind"] == "extraction"
        ]
    provenance: dict[str, str] = {
        "graph": inspect.getfile(LangGraphExtraction),
        "state": inspect.getfile(ExtractionState),
    }
    assert all(Path(path).is_relative_to(Path.cwd()) for path in provenance.values())
    (options.root / f"{options.phase}-provenance.json").write_text(json.dumps(provenance, indent=2))
    (options.root / f"{options.phase}.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )
    (options.root / f"{options.phase}-calls.json").write_text(
        json.dumps(CountingHandler.calls, indent=2)
    )


if __name__ == "__main__":
    asyncio.run(main())
