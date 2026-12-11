"""Application orchestration used by extraction execution adapters."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from uuid import UUID

from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    ClarificationWorkflow,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_steps import (
    ExtractionSteps,
)
from solution_architect_ai.application.internal.workflows.extraction.policy import (
    CheckpointFacts,
    ClarificationWait,
    ContinuationAction,
    ExtractionStage,
    ExtractionState,
    clarification_wait,
    continuation_action,
)
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView


@dataclass
class ExtractionWorkflow:
    extraction_steps: ExtractionSteps
    clarification_workflow: ClarificationWorkflow | None

    async def continue_run(
        self,
        run_id: UUID,
        checkpoint: CheckpointFacts,
        execute: Callable[[ContinuationAction], Awaitable[None]],
    ) -> None:
        view: ClarificationView | None = None
        if self.clarification_workflow is not None:
            await self.clarification_workflow.review_answers(run_id)
            view = await self.clarification_workflow.get(run_id)
        await execute(continuation_action(checkpoint, view))
        if self.clarification_workflow is not None and view is not None:
            await self.clarification_workflow.acknowledge(run_id, view.resume_version)

    async def run_stage(self, stage: ExtractionStage, state: ExtractionState) -> ExtractionState:
        run_id: UUID = UUID(state.run_id)
        match stage:
            case ExtractionStage.PREPARE:
                await self.extraction_steps.prepare(run_id)
            case ExtractionStage.EXTRACT:
                return replace(
                    state, index=await self.extraction_steps.extract(run_id, state.index)
                )
            case ExtractionStage.MERGE:
                await self.extraction_steps.validate_completed_parts(run_id)
            case ExtractionStage.VERIFY:
                await self.extraction_steps.verify(run_id)
            case ExtractionStage.SAVE:
                await self.save(run_id)
            case ExtractionStage.CLARIFY | ExtractionStage.COMPLETE:
                await self.run_clarification_stage(stage, run_id, state.cycle)
            case _:
                raise ValueError("Unsupported extraction stage")
        return state

    async def run_clarification_stage(
        self, stage: ExtractionStage, run_id: UUID, cycle: int
    ) -> None:
        if self.clarification_workflow is None:
            return
        if stage == ExtractionStage.CLARIFY:
            await self.clarification_workflow.prepare_questions(run_id)
        else:
            await self.clarification_workflow.complete(run_id, cycle)

    async def save(self, run_id: UUID) -> None:
        if self.clarification_workflow is None:
            await self.extraction_steps.save(run_id)
        else:
            await self.extraction_steps.save_candidates(run_id)

    async def wait_for_clarification(self, run_id: UUID) -> ClarificationWait | None:
        if self.clarification_workflow is None:
            return None
        view: ClarificationView = await self.clarification_workflow.get(run_id)
        decision: ClarificationWait = clarification_wait(view)
        if decision.blocked:
            await self.clarification_workflow.waiting(run_id)
        return decision
