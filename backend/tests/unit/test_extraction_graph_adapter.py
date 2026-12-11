from typing import cast
from uuid import UUID, uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    ClarificationWorkflow,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_steps import (
    ExtractionSteps,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
)
from solution_architect_ai.infrastructure.extraction_graph import LangGraphExtraction


class RecordingSteps:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def prepare(self, run_id: UUID) -> None:
        self.calls.append(f"prepare:{run_id}")

    async def extract(self, _run_id: UUID, index: int) -> int:
        self.calls.append(f"extract:{index}")
        return index + 1

    async def has_more(self, _run_id: UUID, index: int) -> bool:
        return index < 2

    async def validate_completed_parts(self, _run_id: UUID) -> None:
        self.calls.append("merge")

    async def verify(self, _run_id: UUID) -> None:
        self.calls.append("verify")

    async def save(self, _run_id: UUID) -> None:
        self.calls.append("save_final")

    async def save_candidates(self, _run_id: UUID) -> None:
        self.calls.append("save_candidates")

    def release_context(self, _run_id: UUID) -> None:
        self.calls.append("release")


class RecordingClarifications:
    def __init__(self, run_id: UUID) -> None:
        self.current: ClarificationView = ClarificationView(
            run_id=run_id,
            history_id=uuid4(),
            questions=[
                ClarificationQuestion(
                    id=uuid4(),
                    gap_key="mandatory-conflict",
                    text="Which constraint applies?",
                    basis="Sources disagree",
                    dependent_decision="Select the constraint",
                    blocking=True,
                    requirement_ids=[uuid4()],
                    sources=[],
                    status="answered",
                    mandatory_conflict="contradiction",
                )
            ],
        )
        self.calls: list[str] = []
        self.fail_complete: bool = False
        self.new_resume_version: int | None = None

    async def review_answers(self, _run_id: UUID) -> None:
        self.calls.append("review_answers")

    async def get(self, _run_id: UUID) -> ClarificationView:
        return self.current.model_copy(deep=True)

    async def prepare_questions(self, _run_id: UUID) -> None:
        self.calls.append("prepare_questions")
        self.current.initialized = True

    async def waiting(self, _run_id: UUID) -> None:
        self.calls.append("waiting")

    async def complete(self, _run_id: UUID, expected_cycle: int) -> None:
        self.calls.append(f"complete:{expected_cycle}")
        if self.fail_complete:
            raise RuntimeError("completion failed")
        if self.new_resume_version is not None:
            self.current.resume_version = self.new_resume_version
            self.current.resume_pending = True

    async def acknowledge(self, _run_id: UUID, version: int) -> None:
        self.calls.append(f"acknowledge:{version}")
        if self.current.resume_version == version:
            self.current.resume_pending = False


def memory_graph(
    steps: RecordingSteps, clarification: RecordingClarifications | None = None
) -> LangGraphExtraction:
    # Exercise real LangGraph checkpoint/interrupt semantics without PostgreSQL.
    checkpointer: InMemorySaver = InMemorySaver()
    return LangGraphExtraction(
        cast(ExtractionSteps, steps),
        cast(AsyncPostgresSaver, checkpointer),
        cast(ClarificationWorkflow | None, clarification),
    )


@pytest.mark.anyio
async def test_adapter_executes_the_stage_sequence_and_recovers_completed_extraction() -> None:
    run_id: UUID = uuid4()
    steps: RecordingSteps = RecordingSteps()
    graph: LangGraphExtraction = memory_graph(steps)
    await graph.run(run_id)
    assert steps.calls == [
        f"prepare:{run_id}",
        "extract:0",
        "extract:1",
        "merge",
        "verify",
        "save_final",
        "release",
    ]
    await graph.run(run_id)
    assert steps.calls[-2:] == ["save_final", "release"]
    assert steps.calls.count(f"prepare:{run_id}") == 1


@pytest.mark.anyio
async def test_explicit_resume_can_interrupt_again_until_mandatory_conflict_is_resolved() -> None:
    run_id: UUID = uuid4()
    steps: RecordingSteps = RecordingSteps()
    clarification: RecordingClarifications = RecordingClarifications(run_id)
    graph: LangGraphExtraction = memory_graph(steps, clarification)
    await graph.run(run_id)
    assert "save_candidates" in steps.calls
    assert "save_final" not in steps.calls
    assert clarification.calls == [
        "review_answers",
        "prepare_questions",
        "waiting",
        "acknowledge:0",
    ]
    clarification.current.resume_pending = True
    clarification.current.resume_version = 4
    await graph.run(run_id)
    assert clarification.calls[-4:] == [
        "review_answers",
        "waiting",
        "waiting",
        "acknowledge:4",
    ]
    assert not any(call.startswith("complete:") for call in clarification.calls)
    clarification.current.questions[0].mandatory_conflict_resolved = True
    await graph.run(run_id)
    assert clarification.calls[-3:] == ["review_answers", "complete:0", "acknowledge:4"]
    assert steps.calls.count(f"prepare:{run_id}") == 1


@pytest.mark.anyio
async def test_new_cycle_skips_extraction_and_acknowledges_observed_resume_version() -> None:
    run_id: UUID = uuid4()
    steps: RecordingSteps = RecordingSteps()
    clarification: RecordingClarifications = RecordingClarifications(run_id)
    graph: LangGraphExtraction = memory_graph(steps, clarification)
    await graph.run(run_id)
    clarification.current.cycle = 1
    clarification.current.resume_pending = True
    clarification.current.resume_version = 8
    clarification.new_resume_version = 9
    clarification.current.questions[0].mandatory_conflict_resolved = True
    await graph.run(run_id)
    assert clarification.calls[-3:] == ["review_answers", "complete:1", "acknowledge:8"]
    assert steps.calls.count(f"prepare:{run_id}") == 1
    assert steps.calls.count("save_candidates") == 1
    assert clarification.current.resume_version == 9
    assert clarification.current.resume_pending


@pytest.mark.anyio
async def test_failed_continuation_retains_pending_resume_and_releases_context() -> None:
    run_id: UUID = uuid4()
    steps: RecordingSteps = RecordingSteps()
    clarification: RecordingClarifications = RecordingClarifications(run_id)
    graph: LangGraphExtraction = memory_graph(steps, clarification)
    await graph.run(run_id)
    clarification.current.questions[0].mandatory_conflict_resolved = True
    clarification.current.resume_pending = True
    clarification.current.resume_version = 3
    clarification.fail_complete = True
    with pytest.raises(RuntimeError, match="completion failed"):
        await graph.run(run_id)
    assert clarification.current.resume_pending
    assert "acknowledge:3" not in clarification.calls
    assert steps.calls[-1] == "release"


@pytest.mark.anyio
async def test_adapter_resumes_legacy_checkpoint_values_and_stage_names_without_cycle() -> None:
    run_id: UUID = uuid4()
    steps: RecordingSteps = RecordingSteps()
    graph: LangGraphExtraction = memory_graph(steps)
    config: RunnableConfig = RunnableConfig(configurable={"thread_id": str(run_id)})
    await graph.state_graph.aupdate_state(
        config, {"run_id": str(run_id), "index": 1}, as_node="extract"
    )
    await graph.run(run_id)
    assert steps.calls == ["extract:1", "merge", "verify", "save_final", "release"]
