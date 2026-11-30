"""Framework-independent extraction transitions and checkpoint continuation policy."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from uuid import UUID

from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView


class ExtractionStage(StrEnum):
    # These names are persisted in existing checkpoints.
    PREPARE = "prepare"
    EXTRACT = "extract"
    MERGE = "merge"
    VERIFY = "verify"
    SAVE = "save"
    CLARIFY = "clarify"
    WAIT_INPUT = "wait_input"
    COMPLETE = "complete"


STAGE_SEQUENCE: Final[tuple[ExtractionStage, ...]] = tuple(ExtractionStage)


@dataclass
class ExtractionState:
    run_id: str
    index: int
    cycle: int = 0
    clarification_only: bool = False


@dataclass(frozen=True)
class CheckpointFacts:
    exists: bool
    pending: bool = False
    interrupted: bool = False
    cycle: int = 0


class ContinuationKind(StrEnum):
    START = "start"
    CONTINUE = "continue"
    RESUME = "resume"
    START_CLARIFICATION = "start_clarification"
    SAVE_FINAL = "save_final"
    NONE = "none"


@dataclass(frozen=True)
class ContinuationAction:
    kind: ContinuationKind
    cycle: int = 0
    resume_version: int = 0


@dataclass(frozen=True)
class ClarificationWait:
    cycle: int
    blocked: bool
    question_ids: tuple[UUID, ...]


def entry_stage(state: ExtractionState) -> ExtractionStage:
    return ExtractionStage.WAIT_INPUT if state.clarification_only else ExtractionStage.PREPARE


def next_extraction_stage(*, has_more: bool) -> ExtractionStage:
    return ExtractionStage.EXTRACT if has_more else ExtractionStage.MERGE


def clarification_wait(view: ClarificationView) -> ClarificationWait:
    return ClarificationWait(
        cycle=view.cycle,
        blocked=any(question.blocks_completion for question in view.questions),
        question_ids=tuple(question.id for question in view.questions if question.status == "open"),
    )


def can_resume(view: ClarificationView) -> bool:
    # A requested continuation may review evidence and interrupt again; it does not
    # authorize finalizing unresolved mandatory contradictions.
    return (view.resume_pending and view.resume_version > 0) or (
        view.initialized and not clarification_wait(view).blocked
    )


def continuation_action(
    checkpoint: CheckpointFacts, view: ClarificationView | None
) -> ContinuationAction:
    if not checkpoint.exists:
        return ContinuationAction(ContinuationKind.START)
    if view is None:
        return ContinuationAction(
            ContinuationKind.CONTINUE if checkpoint.pending else ContinuationKind.SAVE_FINAL
        )
    if checkpoint.cycle > view.cycle:
        raise ValueError("Invalid checkpoint clarification cycle")
    if checkpoint.cycle != view.cycle:
        return ContinuationAction(ContinuationKind.START_CLARIFICATION, view.cycle)
    if checkpoint.pending:
        return resume_action(checkpoint, view)
    if view.initialized and not any(cycle.cycle == view.cycle for cycle in view.completed_cycles):
        return ContinuationAction(ContinuationKind.START_CLARIFICATION, view.cycle)
    return ContinuationAction(ContinuationKind.NONE)


def resume_action(checkpoint: CheckpointFacts, view: ClarificationView) -> ContinuationAction:
    if not checkpoint.interrupted:
        return ContinuationAction(ContinuationKind.CONTINUE)
    if can_resume(view):
        return ContinuationAction(ContinuationKind.RESUME, view.cycle, view.resume_version)
    return ContinuationAction(ContinuationKind.NONE)
