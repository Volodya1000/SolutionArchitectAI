from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.application.internal.workflows.extraction.policy import (
    STAGE_SEQUENCE,
    CheckpointFacts,
    ContinuationAction,
    ContinuationKind,
    ExtractionStage,
    ExtractionState,
    can_resume,
    clarification_wait,
    continuation_action,
    entry_stage,
    next_extraction_stage,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
    CompletedCycle,
    QuestionStatus,
)

RUN_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000001")
QUESTION_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")


def clarification_view(**changes: object) -> ClarificationView:
    return ClarificationView.model_validate(
        {"run_id": RUN_ID, "history_id": RUN_ID, "initialized": True, **changes}
    )


def question(
    status: QuestionStatus = "open", *, mandatory: bool = False, resolved: bool = False
) -> ClarificationQuestion:
    return ClarificationQuestion(
        id=QUESTION_ID,
        gap_key="requirement-conflict",
        text="Which constraint applies?",
        basis="Sources disagree",
        dependent_decision="Select the constraint",
        blocking=True,
        requirement_ids=[RUN_ID],
        sources=[],
        status=status,
        mandatory_conflict="contradiction" if mandatory else None,
        mandatory_conflict_resolved=resolved,
    )


def test_stage_identifiers_and_order_remain_checkpoint_compatible() -> None:
    assert [stage.value for stage in STAGE_SEQUENCE] == [
        "prepare",
        "extract",
        "merge",
        "verify",
        "save",
        "clarify",
        "wait_input",
        "complete",
    ]
    assert entry_stage(ExtractionState(str(RUN_ID), 0)) == ExtractionStage.PREPARE
    assert entry_stage(ExtractionState(str(RUN_ID), 0, 2, True)) == ExtractionStage.WAIT_INPUT
    assert next_extraction_stage(has_more=True) == ExtractionStage.EXTRACT
    assert next_extraction_stage(has_more=False) == ExtractionStage.MERGE


@pytest.mark.parametrize(
    ("checkpoint", "expected"),
    [
        (CheckpointFacts(False), ContinuationKind.START),
        (CheckpointFacts(True, pending=True), ContinuationKind.CONTINUE),
        (CheckpointFacts(True), ContinuationKind.SAVE_FINAL),
    ],
)
def test_extraction_without_clarification_continues_or_saves_final(
    checkpoint: CheckpointFacts, expected: ContinuationKind
) -> None:
    assert continuation_action(checkpoint, None) == ContinuationAction(expected)


def test_missing_checkpoint_starts_initial_cycle_despite_current_clarification_cycle() -> None:
    assert continuation_action(CheckpointFacts(False), clarification_view(cycle=3)) == (
        ContinuationAction(ContinuationKind.START)
    )


@pytest.mark.parametrize("pending", [False, True])
def test_stale_checkpoint_starts_clarification_without_repeating_extraction(pending: bool) -> None:
    assert continuation_action(
        CheckpointFacts(True, pending=pending, interrupted=True, cycle=0),
        clarification_view(cycle=1),
    ) == ContinuationAction(ContinuationKind.START_CLARIFICATION, cycle=1)


def test_future_checkpoint_is_rejected() -> None:
    with pytest.raises(ValueError, match="Invalid checkpoint clarification cycle"):
        continuation_action(CheckpointFacts(True, cycle=2), clarification_view(cycle=1))


def test_uninterrupted_pending_checkpoint_continues_even_with_open_blockers() -> None:
    assert continuation_action(
        CheckpointFacts(True, pending=True), clarification_view(questions=[question()])
    ) == ContinuationAction(ContinuationKind.CONTINUE)


@pytest.mark.parametrize("initialized", [False, True])
def test_interrupted_checkpoint_without_resume_readiness_waits(initialized: bool) -> None:
    assert continuation_action(
        CheckpointFacts(True, pending=True, interrupted=True),
        clarification_view(initialized=initialized, questions=[question()]),
    ) == ContinuationAction(ContinuationKind.NONE)


@pytest.mark.parametrize("status", ["open", "answered", "assumed"])
def test_explicit_resume_does_not_allow_finalizing_unresolved_mandatory_conflict(
    status: QuestionStatus,
) -> None:
    view: ClarificationView = clarification_view(
        cycle=2,
        questions=[question(status, mandatory=True)],
        resume_pending=True,
        resume_version=7,
    )
    assert can_resume(view)
    assert clarification_wait(view).blocked
    assert continuation_action(
        CheckpointFacts(True, pending=True, interrupted=True, cycle=2), view
    ) == ContinuationAction(ContinuationKind.RESUME, cycle=2, resume_version=7)


def test_zero_resume_version_does_not_override_a_blocker() -> None:
    view: ClarificationView = clarification_view(
        questions=[question()], resume_pending=True, resume_version=0
    )
    assert not can_resume(view)


def test_resolved_mandatory_answer_recovers_without_explicit_resume() -> None:
    view: ClarificationView = clarification_view(
        questions=[question("answered", mandatory=True, resolved=True)]
    )
    assert not clarification_wait(view).blocked
    assert continuation_action(
        CheckpointFacts(True, pending=True, interrupted=True), view
    ) == ContinuationAction(ContinuationKind.RESUME)


def test_wait_payload_lists_only_open_questions_but_answered_conflicts_still_block() -> None:
    view: ClarificationView = clarification_view(questions=[question("answered", mandatory=True)])
    assert clarification_wait(view).blocked
    assert not clarification_wait(view).question_ids
    view.questions.append(question())
    assert clarification_wait(view).question_ids == (QUESTION_ID,)


@pytest.mark.parametrize("initialized", [False, True])
def test_finished_checkpoint_restarts_only_initialized_uncompleted_cycle(initialized: bool) -> None:
    assert continuation_action(
        CheckpointFacts(True, cycle=1), clarification_view(cycle=1, initialized=initialized)
    ) == ContinuationAction(
        ContinuationKind.START_CLARIFICATION if initialized else ContinuationKind.NONE,
        cycle=1 if initialized else 0,
    )


def test_finished_checkpoint_does_not_repeat_completed_current_cycle() -> None:
    view: ClarificationView = clarification_view(
        cycle=1,
        completed_cycles=[
            CompletedCycle(cycle=1, completed_at=datetime(2026, 1, 1, tzinfo=UTC), decision_ids=[])
        ],
    )
    assert continuation_action(CheckpointFacts(True, cycle=1), view) == ContinuationAction(
        ContinuationKind.NONE
    )
