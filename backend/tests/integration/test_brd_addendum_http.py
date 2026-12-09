import asyncio
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_analysis_http import BRD, complete_reporting_analysis
from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumBasis,
    BrdAddendumView,
    PreparedBrdAddendum,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    SourceRef,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.clarifications.clarification_models import (
    QuestionRevisionRow,
)
from solution_architect_ai.persistence.models import TaskRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def answer_source(client: httpx.AsyncClient) -> tuple[DocumentVersionView, str]:
    version: DocumentVersionView
    extraction: ExtractionView
    version, extraction = await complete_reporting_analysis(client, RunStatus.WAITING_INPUT)
    response: httpx.Response = await client.get(f"/api/extractions/{extraction.id}/clarifications")
    state: ClarificationView = ClarificationView.model_validate_json(response.content)
    answered: httpx.Response = await client.post(
        f"/api/extractions/{extraction.id}/questions/{state.questions[0].id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": state.questions[0].revision,
            "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
            "kind": "answer",
            "text": "Уточнение архитектора: хранить 45 дней.",
            "basis": "Согласованная политика хранения",
        },
    )
    assert answered.status_code == 200, answered.text
    return version, f"/api/document-versions/{version.version_id}"


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_authored_addendum_retry_concurrency_and_v1_survive_v2(
    analysis_client: httpx.AsyncClient,
) -> None:
    version: DocumentVersionView
    path: str
    version, path = await answer_source(analysis_client)
    sources_response: httpx.Response = await analysis_client.get(f"{path}/addendum-sources")
    assert sources_response.status_code == 200, sources_response.text
    sources: list[AddendumBasis] = TypeAdapter(list[AddendumBasis]).validate_json(
        sources_response.content
    )
    assert len(sources) == 1
    pins: list[dict[str, object]] = [
        {"decision_id": str(sources[0].decision.decision_id), "revision": 1}
    ]
    original_parse: httpx.Response = await analysis_client.get(f"{path}/parsed")
    prepared: httpx.Response = await analysis_client.post(
        f"{path}/addendum-prepare", json={"decisions": pins}
    )
    assert prepared.status_code == 200, prepared.text
    draft: PreparedBrdAddendum = PreparedBrdAddendum.model_validate_json(prepared.content)
    assert draft.basis == sources
    assert draft.source == version
    assert (await analysis_client.get(f"{path}/addendums")).json() == []
    text: str = "Ручная редакция архитектора: хранить 60 дней, затем архивировать.  "
    command: dict[str, object] = {"operation_id": str(uuid4()), "decisions": pins, "text": text}
    responses: list[httpx.Response] = list(
        await asyncio.gather(
            *(analysis_client.post(f"{path}/addendums", json=command) for _ in range(3))
        )
    )
    assert [response.status_code for response in responses] == [201, 201, 201]
    saved: BrdAddendumView = BrdAddendumView.model_validate_json(responses[0].content)
    assert [response.json() for response in responses] == [responses[0].json()] * 3
    assert saved.text == text
    assert saved.author == "Локальный архитектор"
    assert saved.source_version_id == version.version_id
    assert saved.source_sha256 == version.sha256
    assert saved.basis == sources
    assert saved.size == len(text.encode())
    mismatch: httpx.Response = await analysis_client.post(
        f"{path}/addendums", json={**command, "text": "Другой текст"}
    )
    assert mismatch.status_code == 409
    await assert_v1_survives_v2(analysis_client, version, responses[0], original_parse, pins)


async def assert_v1_survives_v2(
    analysis_client: httpx.AsyncClient,
    version: DocumentVersionView,
    saved: httpx.Response,
    original_parse: httpx.Response,
    pins: list[dict[str, object]],
) -> None:
    path: str = f"/api/document-versions/{version.version_id}"
    v2: httpx.Response = await analysis_client.post(
        f"/api/documents/{version.file_id}/versions",
        params={"operation_id": str(uuid4()), "filename": "reporting-system-v2.md"},
        content=BRD.read_bytes().replace(b"06:00", b"06:05"),
        headers={"Content-Type": "text/markdown"},
    )
    assert v2.status_code == 201, v2.text
    second: DocumentVersionView = DocumentVersionView.model_validate_json(v2.content)
    assert second.version_id != version.version_id
    assert (await analysis_client.get(f"{path}/content")).content == BRD.read_bytes()
    assert (await analysis_client.get(f"{path}/parsed")).json() == original_parse.json()
    listed: httpx.Response = await analysis_client.get(f"{path}/addendums")
    assert listed.status_code == 200, listed.text
    assert listed.json() == [saved.json()]
    assert (
        await analysis_client.get(f"/api/document-versions/{second.version_id}/addendums")
    ).json() == []
    foreign_basis: httpx.Response = await analysis_client.post(
        f"/api/document-versions/{second.version_id}/addendum-prepare", json={"decisions": pins}
    )
    assert foreign_basis.status_code == 409


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_assumption_revision_and_foreign_task_boundaries(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    version: DocumentVersionView
    decision: DecisionResult
    version, decision = await accepted_assumption(analysis_client)
    path: str = f"/api/document-versions/{version.version_id}"
    pins: list[dict[str, object]] = [{"decision_id": str(decision.decision_id), "revision": 1}]
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "decisions": pins,
        "text": "Принятое допущение",
    }
    assert len((await analysis_client.get(f"{path}/addendum-sources")).json()) == 1
    foreign_id: UUID = await another_task(analysis_sessions)
    foreign: str = f"/api/tasks/{foreign_id}/document-versions/{version.version_id}"
    suffix: str
    for suffix in ["addendum-sources", "addendums"]:
        assert (await analysis_client.get(f"{foreign}/{suffix}")).status_code == 404
    assert (await analysis_client.post(f"{foreign}/addendums", json=command)).status_code == 404
    saved: httpx.Response = await analysis_client.post(f"{path}/addendums", json=command)
    assert saved.status_code == 201, saved.text
    resolved: httpx.Response = await analysis_client.post(
        f"/api/assumptions/{decision.decision_id}/resolve",
        json={
            "operation_id": str(uuid4()),
            "expected_revision": 1,
            "resolution": "reject",
            "reason": "Срок опровергнут",
        },
    )
    assert resolved.status_code == 200, resolved.text
    assert (await analysis_client.get(f"{path}/addendum-sources")).json() == []
    stale: httpx.Response = await analysis_client.post(
        f"{path}/addendums", json={**command, "operation_id": str(uuid4())}
    )
    assert stale.status_code == 409
    replayed: httpx.Response = await analysis_client.post(f"{path}/addendums", json=command)
    assert replayed.status_code == 201
    assert replayed.json() == saved.json()
    await assert_restarted_retrieval(path, saved)


async def assert_restarted_retrieval(path: str, saved: httpx.Response) -> None:
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://restarted"
        ) as restarted,
    ):
        retrieved: httpx.Response = await restarted.get(f"{path}/addendums")
        assert retrieved.status_code == 200, retrieved.text
        assert retrieved.json() == [saved.json()]


async def accepted_assumption(
    analysis_client: httpx.AsyncClient,
) -> tuple[DocumentVersionView, DecisionResult]:
    version: DocumentVersionView
    extraction: ExtractionView
    version, extraction = await complete_reporting_analysis(
        analysis_client, RunStatus.WAITING_INPUT
    )
    response: httpx.Response = await analysis_client.get(
        f"/api/extractions/{extraction.id}/clarifications"
    )
    state: ClarificationView = ClarificationView.model_validate_json(response.content)
    answered: httpx.Response = await analysis_client.post(
        f"/api/extractions/{extraction.id}/questions/{state.questions[0].id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": state.questions[0].revision,
            "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
            "kind": "assumption",
            "text": "Хранить 45 дней.",
            "basis": "Срок требуется уточнить",
            "assumption": {
                "responsible": "Архитектор",
                "verification_condition": "Согласовать срок",
                "consequences": "Недоступность архива",
                "mitigation": "Резервная копия",
            },
        },
    )
    assert answered.status_code == 200, answered.text
    return version, DecisionResult.model_validate_json(answered.content)


async def another_task(analysis_sessions: async_sessionmaker[AsyncSession]) -> UUID:
    foreign_id: UUID = uuid4()
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        original: TaskRow | None = await session.get(TaskRow, DEFAULT_TASK_ID)
        assert original is not None
        session.add(
            TaskRow(
                id=foreign_id,
                project_id=original.project_id,
                title="Другая задача",
                repository_id=original.repository_id,
            )
        )
    return foreign_id


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_addendum_uses_answer_run_sources_when_question_revision_is_reused(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    version: DocumentVersionView
    path: str
    version, path = await answer_source(analysis_client)
    initial: list[AddendumBasis] = TypeAdapter(list[AddendumBasis]).validate_json(
        (await analysis_client.get(f"{path}/addendum-sources")).content
    )
    assert len(initial) == 1
    # A reused question has one history snapshot but distinct source bindings per run.
    uploaded: httpx.Response = await analysis_client.post(
        f"/api/documents/{version.file_id}/versions",
        params={"operation_id": str(uuid4()), "filename": "same-content-other-version.md"},
        content=BRD.read_bytes(),
        headers={"Content-Type": "text/markdown"},
    )
    assert uploaded.status_code == 201
    another: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    parsed: ParsedDocument = TypeAdapter(ParsedDocument).validate_json(
        (await analysis_client.get(f"/api/document-versions/{another.version_id}/parsed")).content
    )
    await bind_history_snapshot(analysis_sessions, initial[0], parsed)
    public: ClarificationView = ClarificationView.model_validate_json(
        (
            await analysis_client.get(
                f"/api/extractions/{initial[0].decision.run_id}/clarifications"
            )
        ).content
    )
    assert public.questions[0].sources == initial[0].question.sources
    candidates: list[AddendumBasis] = TypeAdapter(list[AddendumBasis]).validate_json(
        (await analysis_client.get(f"{path}/addendum-sources")).content
    )
    assert candidates == initial
    saved: httpx.Response = await analysis_client.post(
        f"{path}/addendums",
        json={
            "operation_id": str(uuid4()),
            "text": "Дополнение к выбранной исходной версии",
            "decisions": [{"decision_id": str(initial[0].decision.decision_id), "revision": 1}],
        },
    )
    assert saved.status_code == 201, saved.text
    assert BrdAddendumView.model_validate_json(saved.content).basis == initial
    assert (
        await analysis_client.get(f"/api/document-versions/{another.version_id}/addendum-sources")
    ).json() == []


async def bind_history_snapshot(
    sessions: async_sessionmaker[AsyncSession],
    basis: AddendumBasis,
    parsed: ParsedDocument,
) -> None:
    source: SourceRef = basis.question.sources[0]
    fragment: DocumentFragment = next(
        item for item in parsed.fragments if source.quote in item.text
    )
    bound: SourceRef = SourceRef(
        file_id=parsed.file_id,
        version_id=parsed.version_id,
        sha256=parsed.sha256,
        fragment_id=str(fragment.fragment_id),
        locator=source.locator,
        quote=source.quote,
        status=source.status,
        reason=source.reason,
    )
    session: AsyncSession
    async with sessions() as session, session.begin():
        row: QuestionRevisionRow | None = await session.get(
            QuestionRevisionRow, (basis.question.id, basis.decision.question_revision)
        )
        assert row is not None
        snapshot: ClarificationQuestion = ClarificationQuestion.model_validate_json(
            row.snapshot_json
        )
        snapshot.sources = [bound]
        snapshot.requirement_ids = [uuid4()]
        row.snapshot_json = snapshot.model_dump_json()
