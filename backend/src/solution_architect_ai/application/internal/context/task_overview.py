from typing import Literal

from solution_architect_ai.application.models.inbound.overview_models import (
    OverviewAction,
    OverviewActionKind,
    OverviewAnalyses,
    OverviewAnalysis,
    OverviewAnalysisArtifact,
    OverviewArchitecture,
    OverviewArchitectureView,
    OverviewLinks,
    OverviewMetric,
    OverviewMetricKind,
    OverviewQuestion,
    SelectedOverviewAnalysis,
    TaskOverview,
)
from solution_architect_ai.application.models.outbound.overview_models import (
    StoredOverviewAnalysis,
    StoredOverviewArchitecture,
    StoredOverviewQuestion,
    StoredSelectedOverviewAnalysis,
    StoredTaskOverview,
)
from solution_architect_ai.domain.runs import RunStatus


def analysis_link(analysis: StoredOverviewAnalysis) -> str:
    return f"/requirements?run={analysis.id}"


def model_link(
    architecture: StoredOverviewArchitecture | OverviewArchitecture | None,
    analysis: StoredOverviewAnalysis | None,
) -> str:
    query: list[str] = []
    if architecture is not None:
        query.append(f"draft={architecture.draft_version}")
    if analysis is not None:
        query.append(f"run={analysis.id}")
    return "/model" + ("?" + "&".join(query) if query else "")


def overview_analysis(analysis: StoredOverviewAnalysis) -> OverviewAnalysis:
    return OverviewAnalysis(
        id=analysis.id,
        status=analysis.status,
        created_at=analysis.created_at,
        cycle=analysis.cycle,
        model=analysis.model,
        href=analysis_link(analysis),
    )


def selected_analysis(
    analysis: StoredSelectedOverviewAnalysis | None,
) -> SelectedOverviewAnalysis | None:
    if analysis is None:
        return None
    return SelectedOverviewAnalysis(
        **overview_analysis(analysis).model_dump(),
        resume_version=analysis.resume_version,
        resume_pending=analysis.resume_pending,
        coverage_complete=analysis.coverage_complete,
        analysis_scope=analysis.analysis_scope,
        blocking_questions_count=analysis.blocking_questions_count,
        requirements_count=analysis.requirements_count,
        open_questions_count=analysis.open_questions_count,
        questions_count=analysis.questions_count,
        open_risks_count=analysis.open_risks_count,
    )


def overview_architecture(snapshot: StoredTaskOverview) -> OverviewArchitecture | None:
    architecture: StoredOverviewArchitecture | None = snapshot.architecture
    if architecture is None:
        return None
    analysis: StoredSelectedOverviewAnalysis | None = snapshot.selected_analysis
    task_url: str = f"/api/tasks/{snapshot.task.id}"
    artifacts: list[OverviewAnalysisArtifact] = []
    if (
        architecture.artifacts_available
        and architecture.analysis_id is not None
        and architecture.cycle is not None
    ):
        artifact: Literal["A-01", "A-06", "A-07"]
        for artifact in ("A-01", "A-06", "A-07"):
            artifacts.append(
                OverviewAnalysisArtifact(
                    artifact=artifact,
                    href=(
                        f"{task_url}/architecture/analyses/{architecture.analysis_id}/artifacts/{artifact}"
                        f"?cycle={architecture.cycle}"
                    ),
                )
            )
    return OverviewArchitecture(
        draft_version=architecture.draft_version,
        last_valid_version=architecture.last_valid_version,
        valid=architecture.valid,
        analysis_id=architecture.analysis_id,
        cycle=architecture.cycle,
        selected_analysis_matches=analysis is not None
        and architecture.analysis_id == analysis.id
        and architecture.cycle == analysis.cycle
        and architecture.resume_version == analysis.resume_version,
        views_count=architecture.views_count,
        views=[
            OverviewArchitectureView(
                id=view.id,
                name=view.name,
                kind=view.kind,
                href=f"{model_link(architecture, analysis)}&view={view.id}",
            )
            for view in architecture.views
        ],
        has_more_views=architecture.views_count > len(architecture.views),
        available_artifacts=artifacts,
    )


def next_action(
    snapshot: StoredTaskOverview,
    architecture: OverviewArchitecture | None,
    question: OverviewQuestion | None,
    *,
    can_write: bool,
) -> OverviewAction:
    analysis: StoredSelectedOverviewAnalysis | None = snapshot.selected_analysis
    if analysis is None:
        return OverviewAction(
            kind=(
                OverviewActionKind.START_ANALYSIS
                if can_write and snapshot.documents_count
                else OverviewActionKind.UPLOAD_DOCUMENTS
                if can_write
                else OverviewActionKind.VIEW_DOCUMENTS
            ),
            href="/documents",
        )
    answer_allowed: bool = analysis.status not in {
        RunStatus.CANCELLED,
        RunStatus.CANCELLING,
        RunStatus.FAILED,
    }
    if answer_allowed and can_write and question is not None:
        return OverviewAction(
            kind=OverviewActionKind.ANSWER_QUESTION,
            href=question.href,
            question_id=question.id,
            question=question,
        )
    if (
        analysis.status == RunStatus.COMPLETED
        and architecture is not None
        and architecture.selected_analysis_matches
    ):
        return OverviewAction(
            kind=OverviewActionKind.VIEW_ARCHITECTURE,
            href=model_link(architecture, analysis),
        )
    return OverviewAction(kind=OverviewActionKind.VIEW_ANALYSIS, href=analysis_link(analysis))


def overview_question(
    question: StoredOverviewQuestion, analysis: StoredOverviewAnalysis
) -> OverviewQuestion:
    return OverviewQuestion(
        **question.model_dump(),
        href=f"/questions?run={analysis.id}&question={question.id}",
    )


def task_overview(snapshot: StoredTaskOverview, *, can_write: bool) -> TaskOverview:
    analysis: StoredSelectedOverviewAnalysis | None = snapshot.selected_analysis
    architecture: OverviewArchitecture | None = overview_architecture(snapshot)
    questions: list[OverviewQuestion] = (
        [overview_question(question, analysis) for question in snapshot.questions]
        if analysis is not None
        else []
    )
    actionable_question: OverviewQuestion | None = (
        overview_question(snapshot.next_question, analysis)
        if snapshot.next_question is not None and analysis is not None
        else None
    )
    run_query: str = f"?run={analysis.id}" if analysis is not None else ""
    links: OverviewLinks = OverviewLinks(
        questions=(
            f"/questions{run_query}&questions=open" if run_query else "/questions?questions=open"
        ),
        analysis=analysis_link(analysis) if analysis is not None else None,
        architecture=model_link(architecture, analysis),
    )
    return TaskOverview(
        documents_count=snapshot.documents_count,
        project=snapshot.project,
        task=snapshot.task,
        analyses=OverviewAnalyses(
            items=[overview_analysis(item) for item in snapshot.analyses[:30]],
            has_more=len(snapshot.analyses) > 30,
        ),
        selected_analysis=selected_analysis(analysis),
        architecture=architecture,
        metrics=[
            OverviewMetric(
                kind=OverviewMetricKind.REQUIREMENTS,
                count=analysis.requirements_count if analysis is not None else 0,
                href=links.analysis or "/requirements",
            ),
            OverviewMetric(
                kind=OverviewMetricKind.QUESTIONS,
                count=analysis.open_questions_count if analysis is not None else 0,
                href=links.questions,
            ),
            OverviewMetric(
                kind=OverviewMetricKind.VIEWS,
                count=architecture.views_count if architecture is not None else 0,
                href=links.architecture,
            ),
            # Existing analysis artifacts are intermediate JSON projections. No
            # final seven-artifact export is implemented, so none is ready yet.
            OverviewMetric(
                kind=OverviewMetricKind.ARTIFACTS,
                count=0,
                expected_count=7,
                href=f"/{run_query}#overview-artifacts",
            ),
        ],
        questions=questions,
        next_action=next_action(snapshot, architecture, actionable_question, can_write=can_write),
        links=links,
    )
