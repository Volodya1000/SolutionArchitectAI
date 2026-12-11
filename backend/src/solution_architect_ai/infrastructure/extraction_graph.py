from dataclasses import replace
from itertools import pairwise
from typing import Protocol, TypedDict
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.errors import GraphRecursionError, InvalidUpdateError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot, interrupt
from psycopg import Error
from psycopg_pool import PoolTimeout

from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    ClarificationWorkflow,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_steps import (
    ExtractionSteps,
)
from solution_architect_ai.application.internal.workflows.extraction.policy import (
    STAGE_SEQUENCE,
    CheckpointFacts,
    ClarificationWait,
    ContinuationAction,
    ContinuationKind,
    ExtractionStage,
    ExtractionState,
    entry_stage,
    next_extraction_stage,
)
from solution_architect_ai.application.internal.workflows.extraction.workflow import (
    ExtractionWorkflow,
)


class StageNode(Protocol):
    async def __call__(self, state: ExtractionState) -> ExtractionState: ...


class GraphThreadConfig(TypedDict):
    thread_id: str


class LangGraphExtraction:
    def __init__(
        self,
        extraction_steps: ExtractionSteps,
        checkpointer: AsyncPostgresSaver,
        clarification_workflow: ClarificationWorkflow | None = None,
    ) -> None:
        self.extraction_steps: ExtractionSteps = extraction_steps
        self.clarification_workflow: ClarificationWorkflow | None = clarification_workflow
        self.workflow: ExtractionWorkflow = ExtractionWorkflow(
            extraction_steps, clarification_workflow
        )
        graph: StateGraph[ExtractionState] = StateGraph(ExtractionState)
        stage: ExtractionStage
        for stage in STAGE_SEQUENCE:
            graph.add_node(
                stage,
                self.wait_input if stage == ExtractionStage.WAIT_INPUT else self.stage_node(stage),
            )
        graph.add_conditional_edges(
            START,
            self.entry_node,
            {
                ExtractionStage.PREPARE: ExtractionStage.PREPARE,
                ExtractionStage.WAIT_INPUT: ExtractionStage.WAIT_INPUT,
            },
        )
        following: ExtractionStage
        for stage, following in pairwise(STAGE_SEQUENCE):
            if stage != ExtractionStage.EXTRACT:
                graph.add_edge(stage, following)
        graph.add_conditional_edges(
            ExtractionStage.EXTRACT,
            self.next_node,
            {
                ExtractionStage.EXTRACT: ExtractionStage.EXTRACT,
                ExtractionStage.MERGE: ExtractionStage.MERGE,
            },
        )
        graph.add_edge(ExtractionStage.COMPLETE, END)
        self.state_graph: CompiledStateGraph[
            ExtractionState, None, ExtractionState, ExtractionState
        ] = graph.compile(checkpointer=checkpointer)

    async def run(self, run_id: UUID) -> None:
        try:
            await self.invoke(run_id)
        except (Error, PoolTimeout):
            raise StorageUnavailable("checkpoint_unavailable") from None
        except (ValueError, TypeError, InvalidUpdateError, GraphRecursionError):
            raise StoredExtractionCorrupt("checkpoint_corrupt") from None
        finally:
            self.extraction_steps.release_context(run_id)

    async def invoke(self, run_id: UUID) -> None:
        config: RunnableConfig = RunnableConfig(
            configurable=dict(GraphThreadConfig(thread_id=str(run_id))), recursion_limit=1024
        )
        snapshot: object = await self.state_graph.aget_state(config)
        checkpoint: CheckpointFacts = self.checkpoint_facts(snapshot, run_id)

        async def execute(action: ContinuationAction) -> None:
            await self.execute_action(run_id, config, action)

        await self.workflow.continue_run(run_id, checkpoint, execute)

    async def execute_action(
        self, run_id: UUID, config: RunnableConfig, action: ContinuationAction
    ) -> None:
        match action.kind:
            case ContinuationKind.START:
                await self.state_graph.ainvoke(ExtractionState(str(run_id), 0), config)
            case ContinuationKind.START_CLARIFICATION:
                await self.state_graph.ainvoke(
                    ExtractionState(str(run_id), 0, action.cycle, True), config
                )
            case ContinuationKind.CONTINUE:
                await self.state_graph.ainvoke(None, config)
            case ContinuationKind.RESUME:
                await self.state_graph.ainvoke(
                    Command(
                        resume={
                            "run_id": str(run_id),
                            "cycle": action.cycle,
                            "resume_version": action.resume_version,
                        }
                    ),
                    config,
                )
            case ContinuationKind.SAVE_FINAL:
                await self.workflow.save(run_id)
            case ContinuationKind.NONE:
                pass

    @staticmethod
    def checkpoint_facts(snapshot: object, run_id: UUID) -> CheckpointFacts:
        if not isinstance(snapshot, StateSnapshot):
            raise TypeError("Invalid graph snapshot")
        if not snapshot.values:
            return CheckpointFacts(exists=False)
        cycle: int = LangGraphExtraction.checkpoint_cycle(snapshot, run_id)
        return CheckpointFacts(
            exists=True,
            pending=bool(snapshot.next),
            interrupted=any(task.interrupts for task in snapshot.tasks),
            cycle=cycle,
        )

    @staticmethod
    def checkpoint_cycle(snapshot: object, run_id: UUID, current_cycle: int | None = None) -> int:
        if not isinstance(snapshot, StateSnapshot):
            raise TypeError("Invalid graph snapshot")
        values: object = snapshot.values
        if not isinstance(values, dict) or values.get("run_id") != str(run_id):
            raise TypeError("Invalid checkpoint run")
        value: object = values.get("cycle", 0)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
            or (current_cycle is not None and value > current_cycle)
        ):
            raise TypeError("Invalid checkpoint clarification cycle")
        return value

    def stage_node(self, stage: ExtractionStage) -> StageNode:
        async def execute(state: ExtractionState) -> ExtractionState:
            return await self.workflow.run_stage(stage, state)

        return execute

    async def entry_node(self, state: ExtractionState) -> ExtractionStage:
        return entry_stage(state)

    async def next_node(self, state: ExtractionState) -> ExtractionStage:
        return next_extraction_stage(
            has_more=await self.extraction_steps.has_more(UUID(state.run_id), state.index)
        )

    async def wait_input(self, state: ExtractionState) -> ExtractionState:
        decision: ClarificationWait | None = await self.workflow.wait_for_clarification(
            UUID(state.run_id)
        )
        while decision is not None and decision.blocked:
            interrupt(
                {
                    "run_id": state.run_id,
                    "cycle": decision.cycle,
                    "question_ids": [str(question_id) for question_id in decision.question_ids],
                }
            )
            decision = await self.workflow.wait_for_clarification(UUID(state.run_id))
        return replace(state, cycle=decision.cycle) if decision is not None else state
