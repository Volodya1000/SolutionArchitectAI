import asyncio
import json
from datetime import timedelta
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.overview_models import (
    OverviewActionKind,
    TaskOverview,
)
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
    QuestionLinkRow,
    QuestionRevisionRow,
    QuestionRow,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.models import ProjectRow, TaskRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
URL: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}/overview"


async def read_overview(client: httpx.AsyncClient, run_id: UUID | None = None) -> TaskOverview:
    response: httpx.Response = await client.get(
        URL, params={"run_id": str(run_id)} if run_id else {}
    )
    assert response.status_code == 200, response.text
    return TaskOverview.model_validate_json(response.content)


async def test_empty_overview_uses_saved_titles_and_hides_foreign_scope(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    session: AsyncSession
    async with analysis_sessions.begin() as session:
        await session.execute(
            update(TaskRow).where(TaskRow.id == DEFAULT_TASK_ID).values(title="Real task")
        )
        await session.execute(update(ProjectRow).values(title="Real project"))
    view: TaskOverview = await read_overview(analysis_client)
    assert view.task.title == "Real task"
    assert view.project.title == "Real project"
    assert view.selected_analysis is None
    assert view.analyses.items == []
    assert [metric.count for metric in view.metrics] == [0, 0, 0, 0]
    assert view.next_action.kind == OverviewActionKind.UPLOAD_DOCUMENTS
    assert (await analysis_client.get(URL, params={"run_id": str(uuid4())})).status_code == 404
    assert (await analysis_client.get(f"/api/tasks/{uuid4()}/overview")).status_code == 404


@pytest.mark.parametrize("target", ["document", "version"])
async def test_overview_needs_an_available_version_to_offer_analysis(
    analysis_client: httpx.AsyncClient, target: str
) -> None:
    uploaded: httpx.Response = await analysis_client.post(
        "/api/documents",
        params={"operation_id": str(uuid4()), "filename": "brief.md"},
        content=b"# Hall\nShow opening hours.",
        headers={"content-type": "text/markdown"},
    )
    assert uploaded.status_code == 201
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    root: str = f"/api/documents/{version.file_id}"
    if target == "version":
        root += f"/versions/{version.version_id}"
    assert (await analysis_client.put(f"{root}/archive", json={"archived": True})).is_success
    hidden: TaskOverview = await read_overview(analysis_client)
    assert hidden.documents_count == 0
    assert hidden.next_action.kind == OverviewActionKind.UPLOAD_DOCUMENTS
    assert (await analysis_client.put(f"{root}/archive", json={"archived": False})).is_success
    restored: TaskOverview = await read_overview(analysis_client)
    assert restored.documents_count == 1
    assert restored.next_action.kind == OverviewActionKind.START_ANALYSIS


async def test_overview_selects_old_runs_and_blocker_outside_two_question_preview(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    _, extraction = await complete_reporting_analysis(analysis_client)
    latest_id: UUID = uuid4()
    blocker_id: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions.begin() as session:
        for index in range(31):
            run_id: UUID = latest_id if index == 30 else uuid4()
            saved: ExtractionView = ExtractionView.model_validate(
                {
                    **extraction.model_dump(),
                    "id": run_id,
                    "status": RunStatus.WAITING_INPUT,
                    "created_at": extraction.created_at + timedelta(seconds=index + 1),
                }
            )
            snapshot_json: dict[str, object] = saved.model_dump(mode="json")
            snapshot_json["coverage"] = {}
            session.add(
                ExtractionRow(
                    id=run_id,
                    task_id=DEFAULT_TASK_ID,
                    operation_id=uuid4(),
                    payload_digest="payload",
                    config_digest="config",
                    command_json=json.dumps(
                        {
                            "operation_id": str(uuid4()),
                            "version_ids": [str(extraction.version_ids[0])],
                            "analysis_scope": "Scope boundary",
                        }
                    ),
                    snapshot_json=json.dumps(snapshot_json),
                    status=saved.status.value,
                    created_at=saved.created_at,
                )
            )
        await session.flush()
        session.add(ClarificationRunRow(run_id=latest_id, history_id=latest_id, initialized=True))
        await session.flush()
        for index in range(3):
            question: ClarificationQuestion = ClarificationQuestion(
                id=blocker_id if index == 0 else uuid4(),
                gap_key=f"gap-{2 - index}",
                text=f"Question {index}",
                basis=f"Basis {index}",
                dependent_decision=f"Decision {index}",
                blocking=index == 0,
                requirement_ids=[extraction.requirements[index].id],
                sources=[],
                mandatory_conflict="Mandatory rule" if index == 0 else None,
            )
            session.add(
                QuestionRow(
                    id=question.id,
                    task_id=DEFAULT_TASK_ID,
                    history_id=latest_id,
                    gap_key=question.gap_key,
                    created_at=extraction.created_at + timedelta(seconds=index),
                )
            )
            await session.flush()
            session.add(
                QuestionRevisionRow(
                    question_id=question.id,
                    revision=1,
                    status="open",
                    snapshot_json=question.model_dump_json(exclude_defaults=True),
                )
            )
            session.add(
                QuestionLinkRow(
                    run_id=latest_id,
                    question_id=question.id,
                    revision=1,
                    requirement_ids_json=json.dumps([str(question.requirement_ids[0])]),
                    sources_json="[]",
                )
            )
    view: TaskOverview = await read_overview(analysis_client)
    assert view.selected_analysis is not None
    assert view.selected_analysis.id == latest_id
    assert view.selected_analysis.open_questions_count == 3
    assert view.selected_analysis.blocking_questions_count == 1
    assert not view.selected_analysis.coverage_complete
    assert view.selected_analysis.analysis_scope == "Scope boundary"
    assert len(view.analyses.items) == 30
    assert view.analyses.has_more
    assert extraction.id not in {item.id for item in view.analyses.items}
    assert [question.text for question in view.questions] == ["Question 2", "Question 1"]
    assert view.next_action.question_id == blocker_id
    assert view.next_action.question is not None
    assert (
        view.next_action.question.requirements[0].text == extraction.requirements[0].normalized_text
    )
    assert view.next_action.question.requirement_ids == [extraction.requirements[0].id]
    old: TaskOverview = await read_overview(analysis_client, extraction.id)
    assert old.selected_analysis is not None
    assert old.selected_analysis.id == extraction.id
    assert old.selected_analysis.open_questions_count == 0
    assert old.questions == []
    answered: httpx.Response = await analysis_client.post(
        f"/api/extractions/{latest_id}/questions/{blocker_id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": 1,
            "source_versions": [],
            "kind": "answer",
            "text": "Accepted",
            "basis": "Decision",
        },
    )
    assert answered.status_code == 200, answered.text
    refreshed: TaskOverview = await read_overview(analysis_client)
    assert refreshed.selected_analysis is not None
    assert refreshed.selected_analysis.open_questions_count == 2
    assert refreshed.next_action.question_id != blocker_id
    assert refreshed.selected_analysis.resume_version == 1

    assert refreshed.selected_analysis.open_risks_count == 0


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_overview_keeps_open_risk_after_last_question_becomes_assumption(
    analysis_client: httpx.AsyncClient,
) -> None:
    old_run: ExtractionView
    _, old_run = await complete_reporting_analysis(analysis_client, RunStatus.WAITING_INPUT)
    version: DocumentVersionView
    run: ExtractionView
    version, run = await complete_reporting_analysis(analysis_client, RunStatus.WAITING_INPUT)
    response: httpx.Response = await analysis_client.get(
        f"/api/extractions/{run.id}/clarifications"
    )
    view: ClarificationView = ClarificationView.model_validate_json(response.content)
    assert len(view.questions) == 1
    initial: TaskOverview = await read_overview(analysis_client, run.id)
    assert initial.selected_analysis is not None
    assert initial.selected_analysis.open_questions_count == 1
    assert initial.selected_analysis.open_risks_count == 0
    await assert_assumption_preserves_risk(
        analysis_client, run.id, view.questions[0], old_run.id, version
    )


async def assert_assumption_preserves_risk(
    analysis_client: httpx.AsyncClient,
    latest_id: UUID,
    risk_question: ClarificationQuestion,
    old_run: UUID,
    version: DocumentVersionView,
) -> None:
    assumed: httpx.Response = await analysis_client.post(
        f"/api/extractions/{latest_id}/questions/{risk_question.id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": risk_question.revision,
            "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
            "kind": "assumption",
            "text": "Use a provisional deadline",
            "basis": "Waiting for measurement",
            "assumption": {
                "responsible": "Architect",
                "verification_condition": "Measure before release",
                "consequences": "Deadline may be missed",
                "mitigation": "Load test",
            },
        },
    )
    assert assumed.status_code == 200, assumed.text
    await wait_for_completed_analysis(analysis_client, latest_id)
    with_risk: TaskOverview = await read_overview(analysis_client, latest_id)
    assert with_risk.selected_analysis is not None
    assert with_risk.selected_analysis.open_questions_count == 0
    assert with_risk.selected_analysis.open_risks_count == 1
    historical: TaskOverview = await read_overview(analysis_client, old_run)
    assert historical.selected_analysis is not None
    assert historical.selected_analysis.open_risks_count == 0


async def wait_for_completed_analysis(client: httpx.AsyncClient, run_id: UUID) -> None:
    async with asyncio.timeout(30):
        while True:
            response: httpx.Response = await client.get(f"/api/extractions/{run_id}")
            assert response.status_code == 200, response.text
            run: ExtractionView = ExtractionView.model_validate_json(response.content)
            if run.status.terminal:
                assert run.status == RunStatus.COMPLETED, run.model_dump_json()
                return
            await asyncio.sleep(0.05)


async def test_imported_analysis_exposes_intermediate_projections_without_ready_export(
    analysis_client: httpx.AsyncClient,
) -> None:
    _, extraction = await complete_reporting_analysis(analysis_client)
    imported: httpx.Response = await analysis_client.post(
        f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(extraction.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
        },
    )
    assert imported.status_code == 200, imported.text
    view: TaskOverview = await read_overview(analysis_client)
    assert view.architecture is not None
    assert view.architecture.draft_version == 1
    assert view.architecture.analysis_id == extraction.id
    assert view.architecture.selected_analysis_matches
    assert view.metrics[0].count == 45
    assert (view.metrics[3].count, view.metrics[3].expected_count) == (0, 7)
    assert len(view.architecture.available_artifacts) == 3
    for artifact in view.architecture.available_artifacts:
        response: httpx.Response = await analysis_client.get(artifact.href)
        assert response.status_code == 200, response.text
        assert response.json()["artifact"] == artifact.artifact


async def test_corrupt_selected_analysis_fails_instead_of_showing_empty_metrics(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    _, extraction = await complete_reporting_analysis(analysis_client)
    session: AsyncSession
    async with analysis_sessions.begin() as session:
        await session.execute(
            update(ExtractionRow)
            .where(ExtractionRow.id == extraction.id)
            .values(snapshot_json="broken")
        )
    response: httpx.Response = await analysis_client.get(URL)
    assert response.status_code == 500, response.text
    assert response.json() == {"code": "stored_extraction_corrupt"}
