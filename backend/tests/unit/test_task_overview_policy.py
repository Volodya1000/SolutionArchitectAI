from datetime import UTC, datetime
from uuid import UUID

import pytest

from solution_architect_ai.application.internal.context.task_overview import task_overview
from solution_architect_ai.application.models.inbound.overview_models import (
    OverviewActionKind,
    OverviewIdentity,
    TaskOverview,
)
from solution_architect_ai.application.models.outbound.overview_models import (
    StoredOverviewArchitecture,
    StoredOverviewQuestion,
    StoredOverviewView,
    StoredSelectedOverviewAnalysis,
    StoredTaskOverview,
)
from solution_architect_ai.domain.runs import RunStatus


def overview_snapshot(
    *,
    status: RunStatus | None = RunStatus.WAITING_INPUT,
    blocked: bool = False,
    pending: bool = False,
) -> StoredTaskOverview:
    analysis: StoredSelectedOverviewAnalysis | None = (
        StoredSelectedOverviewAnalysis(
            id=UUID(int=3),
            status=status,
            created_at=datetime(2026, 12, 9, tzinfo=UTC),
            cycle=2,
            model="model",
            resume_version=4,
            coverage_complete=True,
            requirements_count=5,
            open_questions_count=0,
            questions_count=1,
            blocking_questions_count=int(blocked),
            resume_pending=pending,
        )
        if status is not None
        else None
    )
    return StoredTaskOverview(
        project=OverviewIdentity(id=UUID(int=1), title="Project"),
        task=OverviewIdentity(id=UUID(int=2), title="Task"),
        analyses=[analysis] if analysis is not None else [],
        selected_analysis=analysis,
        architecture=None,
        questions=[],
        next_question=None,
        documents_count=0,
    )


@pytest.mark.parametrize("can_write", [False, True])
def test_empty_overview_distinguishes_read_access_from_upload(can_write: bool) -> None:
    view: TaskOverview = task_overview(overview_snapshot(status=None), can_write=can_write)
    assert view.next_action.kind == (
        OverviewActionKind.UPLOAD_DOCUMENTS if can_write else OverviewActionKind.VIEW_DOCUMENTS
    )
    assert view.next_action.href == "/documents"
    assert [metric.count for metric in view.metrics] == [0, 0, 0, 0]
    assert view.metrics[3].expected_count == 7
    assert view.selected_analysis is None
    assert view.architecture is None


@pytest.mark.parametrize(
    ("can_write", "blocked", "pending", "expected"),
    [
        (True, False, False, OverviewActionKind.VIEW_ANALYSIS),
        (False, False, False, OverviewActionKind.VIEW_ANALYSIS),
        (True, True, False, OverviewActionKind.VIEW_ANALYSIS),
        (True, False, True, OverviewActionKind.VIEW_ANALYSIS),
    ],
)
def test_waiting_without_an_open_question_links_to_state(
    can_write: bool, blocked: bool, pending: bool, expected: OverviewActionKind
) -> None:
    snapshot: StoredTaskOverview = overview_snapshot(blocked=blocked, pending=pending)
    assert task_overview(snapshot, can_write=can_write).next_action.kind == expected


def test_available_intermediate_artifacts_are_not_finished_exports() -> None:
    snapshot: StoredTaskOverview = overview_snapshot(status=RunStatus.COMPLETED)
    snapshot.architecture = StoredOverviewArchitecture(
        draft_version=9,
        last_valid_version=9,
        valid=True,
        analysis_id=UUID(int=3),
        cycle=2,
        resume_version=4,
        views_count=1,
        artifacts_available=True,
        views=[StoredOverviewView(id=UUID(int=6), name="Взаимодействия", kind="interaction")],
    )
    view: TaskOverview = task_overview(snapshot, can_write=True)
    assert view.architecture is not None
    assert view.architecture.selected_analysis_matches
    assert [artifact.artifact for artifact in view.architecture.available_artifacts] == [
        "A-01",
        "A-06",
        "A-07",
    ]
    assert view.metrics[3].count == 0
    assert view.next_action.kind == OverviewActionKind.VIEW_ARCHITECTURE
    assert view.next_action.href == f"/model?draft=9&run={UUID(int=3)}"
    assert view.links.architecture == view.next_action.href
    assert view.metrics[2].href == view.next_action.href
    assert view.metrics[2].count == 1
    assert [item.href for item in view.architecture.views] == [
        f"/model?draft=9&run={UUID(int=3)}&view={UUID(int=6)}"
    ]
    assert snapshot.selected_analysis is not None
    snapshot.selected_analysis.resume_version = 5
    changed: TaskOverview = task_overview(snapshot, can_write=True)
    assert changed.architecture is not None
    assert not changed.architecture.selected_analysis_matches
    assert len(changed.architecture.available_artifacts) == 3
    assert (
        task_overview(snapshot, can_write=True).next_action.kind == OverviewActionKind.VIEW_ANALYSIS
    )


def test_next_action_carries_blocking_question_outside_preview() -> None:
    snapshot: StoredTaskOverview = overview_snapshot()
    question: StoredOverviewQuestion = StoredOverviewQuestion(
        id=UUID(int=20),
        revision=2,
        text="Blocker",
        basis="Basis",
        dependent_decision="Decision",
        blocking=True,
        requirement_ids=[UUID(int=30)],
        requirements=[],
    )
    snapshot.next_question = question
    view: TaskOverview = task_overview(snapshot, can_write=True)
    assert view.questions == []
    assert view.next_action.kind == OverviewActionKind.ANSWER_QUESTION
    assert view.next_action.question is not None
    assert view.next_action.question.id == UUID(int=20)
    assert view.next_action.href == f"/questions?run={UUID(int=3)}&question={UUID(int=20)}"
    assert (
        task_overview(snapshot, can_write=False).next_action.kind
        == OverviewActionKind.VIEW_ANALYSIS
    )


@pytest.mark.parametrize("status", list(RunStatus))
def test_answer_action_obeys_existing_command_run_statuses(status: RunStatus) -> None:
    snapshot: StoredTaskOverview = overview_snapshot(status=status, pending=True)
    snapshot.next_question = StoredOverviewQuestion(
        id=UUID(int=20),
        revision=1,
        text="Question",
        basis="Basis",
        dependent_decision="Decision",
        blocking=True,
        requirement_ids=[UUID(int=30)],
        requirements=[],
    )
    view: TaskOverview = task_overview(snapshot, can_write=True)
    assert view.selected_analysis is not None
    assert view.selected_analysis.resume_pending
    assert (view.next_action.kind == OverviewActionKind.ANSWER_QUESTION) is (
        status not in {RunStatus.CANCELLED, RunStatus.CANCELLING, RunStatus.FAILED}
    )
