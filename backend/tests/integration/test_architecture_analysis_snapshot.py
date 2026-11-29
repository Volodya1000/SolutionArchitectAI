import asyncio
from collections.abc import AsyncGenerator
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy import URL, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from backend.test_helpers.postgres_isolation import isolated_test_database
from backend.test_helpers.reporting_model import (
    FIXTURES,
    ReportingRequirement,
    reporting_model_server,
)
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.analysis_models import (
    AnalysisArtifactView,
    ImportAnalysis,
    RequirementInput,
    RuleInput,
)
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.application.models.clarification_models import (
    ActorContext,
    ClarificationView,
    DecisionResult,
)
from solution_architect_ai.application.models.document_dto import DocumentVersionView
from solution_architect_ai.application.models.extraction_models import ExtractionView
from solution_architect_ai.config.settings import Settings, load_settings
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.checks import CheckOrigin, CheckOutcome, CheckResult
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureModel, ObjectKind
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RuleException,
    SourcePin,
)
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.architecture.codec import encode_model
from solution_architect_ai.persistence.architecture.models import (
    AnalysisBindingRow,
    AnalysisImportRow,
    AnalysisRequirementMappingRow,
    ArchitectureRevisionRow,
    RequirementRevisionRow,
)
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationRunRow,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
TASK: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")
DRAFT_URL: Final[str] = f"/api/tasks/{TASK}/architecture-draft"


@pytest.fixture(name="analysis_client")
async def reporting_analysis_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> AsyncGenerator[httpx.AsyncClient]:
    endpoint: str
    with_question: object = getattr(request, "param", False)
    assert isinstance(with_question, bool)
    async with reporting_model_server(with_question=with_question) as endpoint:
        monkeypatch.setenv("SAA_MODE", "test")
        monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
        monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
        monkeypatch.setenv("SAA_LLM__BASE_URL", endpoint)
        monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
        monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "16384")
        monkeypatch.setenv("SAA_LLM__APPROXIMATE_CHARS_PER_TOKEN", "1")
        app: FastAPI = create_app()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            yield client


@pytest.fixture(name="analysis_sessions")
async def analysis_sessions_fixture() -> AsyncGenerator[async_sessionmaker[AsyncSession]]:
    settings: Settings = load_settings(Path.cwd(), "test")
    url: URL = URL.create(
        "postgresql+psycopg",
        username=settings.database.user,
        password=settings.database.credentials.password.get_secret_value(),
        host=settings.database.host,
        port=settings.database.port,
        database=settings.database.database,
    )
    engine: AsyncEngine = create_async_engine(url)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def test_full_reporting_pipeline_freezes_initial_artifacts(
    analysis_client: httpx.AsyncClient,
) -> None:
    version: DocumentVersionView
    extraction: ExtractionView
    version, extraction = await complete_reporting_analysis(analysis_client)
    assert len(extraction.requirements) == 11
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": 0,
        "run_id": str(extraction.id),
        "expected_cycle": 0,
        "expected_resume_version": 0,
    }
    response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis", json=command
    )
    assert response.status_code == 200, response.text
    draft: DraftView = DraftView.model_validate_json(response.content)
    assert draft.validation.valid, draft.validation
    assert draft.version == 1
    assert draft.model is not None
    assert draft.model.analysis is not None
    assert len(draft.model.requirements) == 10
    assert {item.code for item in draft.model.requirements} == {
        "R-01",
        "R-02",
        "R-03",
        "R-04",
        "R-05",
        "R-06",
        "R-07",
        "N-01",
        "N-02",
        "N-03",
    }
    assert {item.id for item in draft.model.requirements} == {
        item.id for item in extraction.requirements if item.category != RequirementCategory.DATA
    }
    assert {item.revision for item in draft.model.requirements} == {1}
    assert len(draft.model.objects) == 1
    assert draft.model.objects[0].name == "Данные о продажах"  # noqa: RUF001 - Exact Russian fixture name.
    assert draft.model.analysis.questions == ()
    assert draft.model.analysis.answers == ()
    assert draft.model.analysis.risks == ()
    assert len(draft.model.analysis.source_check_ids) == 11
    assert {pin.version_id for pin in draft.model.analysis.sources} == {version.version_id}
    assert_reporting_records(draft.model)
    artifacts: list[AnalysisArtifactView] = []
    artifact: str
    for artifact in ("A-01", "A-06", "A-07"):
        result: httpx.Response = await analysis_client.get(
            f"/api/tasks/{TASK}/architecture/analyses/{extraction.id}/artifacts/{artifact}"
        )
        assert result.status_code == 200, result.text
        artifacts.append(AnalysisArtifactView.model_validate_json(result.content))
    assert len({artifact.revision.model_digest for artifact in artifacts}) == 1
    assert all(artifact.revision.draft_version == 1 for artifact in artifacts)
    assert all(artifact.model == artifacts[0].model for artifact in artifacts)
    replay: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis", json=command
    )
    assert replay.status_code == 200, replay.text
    assert DraftView.model_validate_json(replay.content) == draft
    conflicting: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis", json={**command, "expected_cycle": 1}
    )
    assert conflicting.status_code == 409, conflicting.text


def assert_reporting_records(model: ArchitectureModel) -> None:
    records: tuple[ReportingRequirement, ...] = TypeAdapter(
        tuple[ReportingRequirement, ...]
    ).validate_json((FIXTURES / "accepted-requirements.json").read_bytes())
    expected: dict[str | None, ReportingRequirement] = {record.code: record for record in records}
    requirement: Requirement
    for requirement in model.requirements:
        record: ReportingRequirement = expected[requirement.code]
        assert (requirement.category, requirement.original_text, requirement.normalized_text) == (
            record.category,
            record.original_text,
            record.normalized_text,
        )
        assert len(requirement.evidence) == 1
        assert requirement.evidence[0].quote == record.quote
    assert model.objects[0].kind == ObjectKind.DATA
    assert len(model.objects[0].provenance.source_ids) == 1
    assert model.analysis is not None
    source_checks: tuple[CheckResult, ...] = tuple(
        check for check in model.checks if check.origin == CheckOrigin.ANALYSIS
    )
    assert len(source_checks) == 11
    assert {check.source_ids[0] for check in source_checks} == {
        pin.id for pin in model.analysis.sources
    }
    assert {check.result for check in source_checks} == {CheckOutcome.PASSED}
    assert {check.method for check in source_checks} == {"original_bytes_and_saved_parse"}
    assert {check.result for check in model.checks if check.origin != CheckOrigin.ANALYSIS} == {
        CheckOutcome.NOT_RUN
    }
    assert model.check_report.method == "not_run"


async def imported_reporting_snapshot(
    client: httpx.AsyncClient,
) -> tuple[DraftView, ExtractionView, dict[str, object]]:
    _version: DocumentVersionView
    extraction: ExtractionView
    _version, extraction = await complete_reporting_analysis(client)
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": 0,
        "run_id": str(extraction.id),
        "expected_cycle": 0,
        "expected_resume_version": 0,
    }
    response: httpx.Response = await client.post(f"{DRAFT_URL}/import-analysis", json=command)
    assert response.status_code == 200, response.text
    return DraftView.model_validate_json(response.content), extraction, command


async def test_later_sql_and_draft_edits_preserve_initial_binding_and_old_operation_result(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    initial: DraftView
    extraction: ExtractionView
    command: dict[str, object]
    initial, extraction, command = await imported_reporting_snapshot(analysis_client)
    assert initial.model is not None
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        await session.execute(
            update(ClarificationRunRow)
            .where(ClarificationRunRow.run_id == extraction.id)
            .values(cycle=1, resume_version=2)
        )
    saved: httpx.Response = await analysis_client.put(
        DRAFT_URL,
        json={
            "expected_version": 1,
            "model_json": encode_model(replace(initial.model, name="Later draft")),
        },
    )
    assert saved.status_code == 200, saved.text
    assert DraftView.model_validate_json(saved.content).version == 2
    replay: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis", json=command
    )
    assert replay.status_code == 200, replay.text
    assert DraftView.model_validate_json(replay.content) == initial
    artifact: str
    for artifact in ("A-01", "A-06", "A-07"):
        response: httpx.Response = await analysis_client.get(
            f"/api/tasks/{TASK}/architecture/analyses/{extraction.id}/artifacts/{artifact}"
        )
        assert response.status_code == 200, response.text
        frozen: AnalysisArtifactView = AnalysisArtifactView.model_validate_json(response.content)
        assert frozen.model == initial.model
        assert frozen.revision.draft_version == 1
        assert (
            frozen.revision.model_digest == sha256(initial.canonical_json.encode()).hexdigest()
            if initial.canonical_json
            else False
        )


@pytest.mark.parametrize("changed", [{"expected_cycle": 1}, {"expected_resume_version": 1}])
async def test_import_rejects_stale_selected_analysis_versions(
    analysis_client: httpx.AsyncClient, changed: dict[str, int]
) -> None:
    _version: DocumentVersionView
    extraction: ExtractionView
    _version, extraction = await complete_reporting_analysis(analysis_client)
    response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(extraction.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
            **changed,
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "analysis_version_conflict"
    assert (await analysis_client.get(DRAFT_URL)).status_code == 404


async def test_snapshot_registry_mapping_and_draft_roll_back_in_one_transaction(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    _version: DocumentVersionView
    extraction: ExtractionView
    _version, extraction = await complete_reporting_analysis(analysis_client)
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": 0,
        "run_id": str(extraction.id),
        "expected_cycle": 0,
        "expected_resume_version": 0,
    }
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        await session.execute(
            text("""CREATE FUNCTION reject_test_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'intentional snapshot failure' USING ERRCODE='23514'; END $$""")
        )
        await session.execute(
            text(
                "CREATE TRIGGER reject_test_snapshot BEFORE INSERT ON architecture_analysis_bindings FOR EACH ROW EXECUTE FUNCTION reject_test_snapshot()"
            )
        )
    with pytest.raises(IntegrityError, match="intentional snapshot failure"):
        await analysis_client.post(f"{DRAFT_URL}/import-analysis", json=command)
    async with analysis_sessions() as session, session.begin():
        assert await session.scalar(select(func.count()).select_from(ArchitectureRevisionRow)) == 0
        assert await session.scalar(select(func.count()).select_from(RequirementRevisionRow)) == 0
        assert (
            await session.scalar(select(func.count()).select_from(AnalysisRequirementMappingRow))
            == 0
        )
        assert await session.scalar(select(func.count()).select_from(AnalysisBindingRow)) == 0
        assert await session.scalar(select(func.count()).select_from(AnalysisImportRow)) == 0
        await session.execute(
            text("DROP TRIGGER reject_test_snapshot ON architecture_analysis_bindings")
        )
        await session.execute(text("DROP FUNCTION reject_test_snapshot()"))
    response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis", json=command
    )
    assert response.status_code == 200, response.text
    assert DraftView.model_validate_json(response.content).version == 1


async def completed_clarifications(client: httpx.AsyncClient, run_id: UUID) -> ClarificationView:
    async with asyncio.timeout(120):
        while True:
            response: httpx.Response = await client.get(f"/api/extractions/{run_id}/clarifications")
            assert response.status_code == 200, response.text
            view: ClarificationView = ClarificationView.model_validate_json(response.content)
            extraction: httpx.Response = await client.get(f"/api/extractions/{run_id}")
            current: ExtractionView = ExtractionView.model_validate_json(extraction.content)
            if current.status.terminal and not view.resume_pending:
                assert current.status == RunStatus.COMPLETED, current.model_dump_json()
                return view
            await asyncio.sleep(0.05)


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_accepted_assumption_and_historical_question_records_remain_immutable(
    analysis_client: httpx.AsyncClient,
) -> None:
    version: DocumentVersionView
    extraction: ExtractionView
    version, extraction = await complete_reporting_analysis(
        analysis_client, RunStatus.WAITING_INPUT
    )
    response: httpx.Response = await analysis_client.get(
        f"/api/extractions/{extraction.id}/clarifications"
    )
    before: ClarificationView = ClarificationView.model_validate_json(response.content)
    assert len(before.questions) == 1
    question_id: UUID = before.questions[0].id
    answered: httpx.Response = await analysis_client.post(
        f"/api/extractions/{extraction.id}/questions/{question_id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": 1,
            "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
            "kind": "assumption",
            "text": "Проверять каждые пять минут",
            "basis": "До проверки владельцем",
            "assumption": {
                "responsible": "Владелец данных",
                "verification_condition": "До приёмки",
                "consequences": "Дополнительная задержка",
                "mitigation": "Измерять задержку",
            },
        },
    )
    assert answered.status_code == 200, answered.text
    decision: DecisionResult = DecisionResult.model_validate_json(answered.content)
    initial: DraftView = await import_selected_cycle(
        analysis_client, await completed_clarifications(analysis_client, extraction.id), 0
    )
    assert initial.model is not None
    assert initial.model.analysis is not None
    snapshot: AnalysisSnapshot = initial.model.analysis
    assert len(snapshot.answers) == len(snapshot.risks) == 1
    assert snapshot.answers[0].decision_id == decision.decision_id
    assert snapshot.answers[0].question_id == question_id
    assert snapshot.answers[0].question_revision == 1
    assert snapshot.answers[0].revision == 1
    assert snapshot.answers[0].author_id == UUID("10000000-0000-4000-8000-000000000003")
    assert snapshot.answers[0].created_at == decision.created_at
    assert snapshot.answers[0].assumption is not None
    assert snapshot.answers[0].assumption.responsible == "Владелец данных"
    assert snapshot.risks[0].id == decision.risk_id
    assert snapshot.risks[0].decision_id == decision.decision_id
    rejected: httpx.Response = await analysis_client.post(
        f"/api/assumptions/{decision.decision_id}/resolve",
        json={
            "operation_id": str(uuid4()),
            "expected_revision": 1,
            "resolution": "reject",
            "reason": "Требуется иной интервал",
        },
    )
    assert rejected.status_code == 200, rejected.text
    replacement: httpx.Response = await analysis_client.post(
        f"/api/extractions/{extraction.id}/questions/{question_id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": 2,
            "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
            "kind": "answer",
            "text": "Проверять каждую минуту",
            "basis": "Решение владельца",
        },
    )
    assert replacement.status_code == 200, replacement.text
    newer: DraftView = await import_selected_cycle(
        analysis_client, await completed_clarifications(analysis_client, extraction.id), 1
    )
    assert newer.model is not None
    assert newer.model.analysis is not None
    assert len(newer.model.analysis.question_history) == 1
    assert newer.model.analysis.question_history[0].id == question_id
    assert newer.model.analysis.question_history[0].revision == 1
    assert newer.model.analysis.question_history[0].text == before.questions[0].text
    assert newer.model.analysis.question_history[0].basis == before.questions[0].basis
    assert {answer.question_revision for answer in newer.model.analysis.answers} == {1, 2}
    initial_artifact: httpx.Response = await analysis_client.get(
        f"/api/tasks/{TASK}/architecture/analyses/{extraction.id}/artifacts/A-07?cycle=0"
    )
    assert initial_artifact.status_code == 200, initial_artifact.text
    assert AnalysisArtifactView.model_validate_json(initial_artifact.content).model == initial.model


async def import_selected_cycle(
    client: httpx.AsyncClient, clarification: ClarificationView, draft_version: int
) -> DraftView:
    response: httpx.Response = await client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": draft_version,
            "run_id": str(clarification.run_id),
            "expected_cycle": clarification.cycle,
            "expected_resume_version": clarification.resume_version,
        },
    )
    assert response.status_code == 200, response.text
    view: DraftView = DraftView.model_validate_json(response.content)
    assert view.validation.valid, view.validation
    return view


async def test_requirement_registry_allocates_evidence_revisions_and_revert() -> None:
    assert hasattr(SqlAlchemyArchitectureStore, "register_requirement_revision"), (
        "immutable registry missing"
    )
    settings: Settings = load_settings(Path.cwd(), "test")
    database: str
    async with isolated_test_database(settings.database) as database:
        url: URL = URL.create(
            "postgresql+psycopg",
            username=settings.database.user,
            password=settings.database.credentials.password.get_secret_value(),
            host=settings.database.host,
            port=settings.database.port,
            database=database,
        )
        engine: AsyncEngine = create_async_engine(url)
        sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine, expire_on_commit=False
        )
        requirement: RequirementInput = RequirementInput(
            uuid4(),
            "R-01",
            RequirementCategory.DATA,
            "Sales data",
            "Retain sales data",
            "needs_review",
        )
        try:
            session: AsyncSession
            async with sessions() as session, session.begin():
                store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
                    session, actor=ActorContext.local(TASK)
                )
                initial: Requirement = await store.register_requirement_revision(
                    WORKSPACE, requirement
                )
                assert initial.revision == 1
                assert (
                    await store.validate_registered_revisions(
                        WORKSPACE,
                        ArchitectureModel(WORKSPACE, "registered", requirements=(initial,)),
                    )
                    == ()
                )
                assert (
                    await store.validate_registered_revisions(
                        WORKSPACE,
                        ArchitectureModel(
                            WORKSPACE,
                            "tampered",
                            requirements=(replace(initial, normalized_text="Different meaning"),),
                        ),
                    )
                )[0].code == "registered_revision_conflict"
            async with sessions() as session, session.begin():
                store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(TASK))
                changed: Requirement = await store.register_requirement_revision(
                    WORKSPACE,
                    replace(requirement, normalized_text="Retain sales data for seven years"),
                )
                assert changed.revision == 2
                assert (
                    await store.register_requirement_revision(
                        WORKSPACE, replace(requirement, normalized_text=changed.normalized_text)
                    )
                ).revision == 2
            async with sessions() as session, session.begin():
                store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(TASK))
                reverted: Requirement = await store.register_requirement_revision(
                    WORKSPACE, requirement
                )
                assert reverted.revision == 3
                assert reverted.id == initial.id
                assert reverted.normalized_text == "Retain sales data"
        finally:
            await engine.dispose()


async def test_evidence_only_change_allocates_new_revision_noop_and_revert(
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    pin: SourcePin = SourcePin(uuid4(), uuid4(), uuid4(), "a" * 64, quote="Original evidence")
    requirement: RequirementInput = RequirementInput(
        uuid4(),
        "R-01",
        RequirementCategory.FUNCTIONAL,
        "Sales data",
        "Retain sales data",
        "needs_review",
        evidence=(pin,),
    )
    changed_input: RequirementInput = replace(
        requirement, evidence=(replace(pin, quote="Changed evidence"),)
    )
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=ActorContext.local(TASK)
        )
        initial: Requirement = await store.register_requirement_revision(WORKSPACE, requirement)
        assert initial.revision == 1
    async with analysis_sessions() as session, session.begin():
        store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(TASK))
        changed: Requirement = await store.register_requirement_revision(WORKSPACE, changed_input)
        assert changed.revision == 2
        assert changed.normalized_text == initial.normalized_text
        assert (await store.register_requirement_revision(WORKSPACE, changed_input)).revision == 2
    async with analysis_sessions() as session, session.begin():
        store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(TASK))
        reverted: Requirement = await store.register_requirement_revision(WORKSPACE, requirement)
        assert reverted.revision == 3
        assert reverted.id == initial.id
        assert reverted.evidence == (pin,)
        assert (
            await store.validate_registered_revisions(
                WORKSPACE, ArchitectureModel(WORKSPACE, "historical", requirements=(initial,))
            )
            == ()
        )


async def test_rule_registry_normalizes_collection_order_and_rejects_revision_collision(
    analysis_sessions: async_sessionmaker[AsyncSession],
) -> None:
    first: RuleException = RuleException(uuid4(), (), "Pilot", "Exception one")
    second: RuleException = RuleException(uuid4(), (), "Legacy", "Exception two")
    rule: RuleInput = RuleInput(
        uuid4(),
        "SEC-01",
        "Protect confidential data",
        "Protected transport",
        True,
        exceptions=(first, second),
    )
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=ActorContext.local(TASK)
        )
        initial: ArchitectureRule = await store.register_rule_revision(WORKSPACE, rule)
        assert initial.revision == 1
    async with analysis_sessions() as session, session.begin():
        store = SqlAlchemyArchitectureStore(session, actor=ActorContext.local(TASK))
        reordered: ArchitectureRule = await store.register_rule_revision(
            WORKSPACE, replace(rule, exceptions=(second, first))
        )
        assert reordered.revision == 1
        changed: ArchitectureRule = await store.register_rule_revision(
            WORKSPACE, replace(rule, mandatory=False)
        )
        assert changed.revision == 2
        issues: tuple[ValidationIssue, ...] = await store.validate_registered_revisions(
            WORKSPACE,
            ArchitectureModel(
                WORKSPACE, "collision", rules=(replace(initial, text="Unrelated text"),)
            ),
        )
        assert len(issues) == 1
        assert issues[0].code == "registered_revision_conflict"
        assert issues[0].entity_id == initial.id


async def test_ordinary_import_diagnoses_registered_revision_content_collision(
    analysis_client: httpx.AsyncClient,
) -> None:
    initial: DraftView
    _extraction: ExtractionView
    _command: dict[str, object]
    initial, _extraction, _command = await imported_reporting_snapshot(analysis_client)
    assert initial.model is not None
    requirement: Requirement = initial.model.requirements[0]
    forged: ArchitectureModel = replace(
        initial.model,
        requirements=(
            replace(requirement, normalized_text="Подменённое требование"),
            *initial.model.requirements[1:],
        ),
    )
    raw: str = encode_model(forged)
    response: httpx.Response = await analysis_client.put(
        DRAFT_URL, json={"expected_version": initial.version, "model_json": raw}
    )
    assert response.status_code == 200, response.text
    draft: DraftView = DraftView.model_validate_json(response.content)
    assert not draft.validation.valid
    assert draft.raw_json == raw
    assert draft.last_valid_version == initial.version
    collisions: tuple[ValidationIssue, ...] = tuple(
        issue for issue in draft.validation.issues if issue.code == "registered_revision_conflict"
    )
    assert len(collisions) == 1
    assert collisions[0].entity_id == requirement.id


async def test_repeat_cycle_reuses_historical_mapping_without_allocating_unused_revision(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    initial: DraftView
    _extraction: ExtractionView
    command: dict[str, object]
    initial, _extraction, command = await imported_reporting_snapshot(analysis_client)
    assert initial.model is not None
    requirement: Requirement = initial.model.requirements[0]
    changed: RequirementInput = RequirementInput(
        requirement.id,
        requirement.code,
        requirement.category,
        requirement.original_text,
        "Changed in another accepted selection",
        requirement.status,
        requirement.evidence,
        requirement.coverage,
    )
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=ActorContext.local(TASK)
        )
        assert (await store.register_requirement_revision(WORKSPACE, changed)).revision == 2
    response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={**command, "operation_id": str(uuid4()), "expected_version": 1},
    )
    assert response.status_code == 200, response.text
    assert DraftView.model_validate_json(response.content) == initial
    async with analysis_sessions() as session:
        assert list(
            await session.scalars(
                select(RequirementRevisionRow.revision)
                .where(RequirementRevisionRow.requirement_id == requirement.id)
                .order_by(RequirementRevisionRow.revision)
            )
        ) == [1, 2]


async def test_analysis_operation_rejects_replay_from_a_changed_server_actor(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    _initial: DraftView
    _extraction: ExtractionView
    command: dict[str, object]
    _initial, _extraction, command = await imported_reporting_snapshot(analysis_client)
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=replace(ActorContext.local(TASK), id=uuid4())
        )
        with pytest.raises(ArchitectureFailure, match="payload") as error:
            await store.find_analysis_import(
                TASK, WORKSPACE, ImportAnalysis.model_validate(command)
            )
        assert error.value.code == "operation_payload_conflict"


async def test_partial_extraction_cannot_be_accepted_as_a_complete_snapshot(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    _version: DocumentVersionView
    extraction: ExtractionView
    _version, extraction = await complete_reporting_analysis(analysis_client)
    incomplete: ExtractionView = extraction.model_copy(deep=True)
    incomplete.coverage.complete = False
    session: AsyncSession
    async with analysis_sessions() as session, session.begin():
        await session.execute(
            update(ExtractionRow)
            .where(ExtractionRow.id == extraction.id)
            .values(snapshot_json=incomplete.model_dump_json())
        )
    response: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(extraction.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "analysis_version_conflict"
    assert (await analysis_client.get(DRAFT_URL)).status_code == 404


async def completed_reporting_assumption(
    client: httpx.AsyncClient,
) -> tuple[ClarificationView, DecisionResult]:
    version: DocumentVersionView
    extraction: ExtractionView
    version, extraction = await complete_reporting_analysis(client, RunStatus.WAITING_INPUT)
    response: httpx.Response = await client.get(f"/api/extractions/{extraction.id}/clarifications")
    assert response.status_code == 200, response.text
    pending: ClarificationView = ClarificationView.model_validate_json(response.content)
    assert len(pending.questions) == 1
    answered: httpx.Response = await client.post(
        f"/api/extractions/{extraction.id}/questions/{pending.questions[0].id}/answers",
        json={
            "operation_id": str(uuid4()),
            "expected_question_revision": 1,
            "source_versions": [{"version_id": str(version.version_id), "sha256": version.sha256}],
            "kind": "assumption",
            "text": "Проверять каждые пять минут",
            "basis": "До проверки владельцем",
            "assumption": {
                "responsible": "Владелец данных",
                "verification_condition": "До приёмки",
                "consequences": "Дополнительная задержка",
                "mitigation": "Измерять задержку",
            },
        },
    )
    assert answered.status_code == 200, answered.text
    return await completed_clarifications(
        client, extraction.id
    ), DecisionResult.model_validate_json(answered.content)


@pytest.mark.parametrize("analysis_client", [True], indirect=True)
async def test_first_import_rejects_assumption_confirmation_after_selected_cycle_completed(
    analysis_client: httpx.AsyncClient,
) -> None:
    completed: ClarificationView
    assumption: DecisionResult
    completed, assumption = await completed_reporting_assumption(analysis_client)
    assert completed.decisions[0].revision == 1
    assert completed.risks[0].status == "open"
    confirmed: httpx.Response = await analysis_client.post(
        f"/api/assumptions/{assumption.decision_id}/resolve",
        json={
            "operation_id": str(uuid4()),
            "expected_revision": 1,
            "resolution": "confirm",
            "reason": "Владелец подтвердил интервал",
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    response: httpx.Response = await analysis_client.get(
        f"/api/extractions/{completed.run_id}/clarifications"
    )
    assert response.status_code == 200, response.text
    current: ClarificationView = ClarificationView.model_validate_json(response.content)
    assert (current.cycle, current.resume_version) == (completed.cycle, completed.resume_version)
    assert current.completed_cycles == completed.completed_cycles
    assert current.decisions[0].revision == 2
    assert current.decisions[0].resolution == "confirmed"
    assert current.risks[0].status == "closed"
    imported: httpx.Response = await analysis_client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(completed.run_id),
            "expected_cycle": completed.cycle,
            "expected_resume_version": completed.resume_version,
        },
    )
    assert imported.status_code == 409, imported.text
    assert imported.json()["code"] == "analysis_version_conflict"
    assert (await analysis_client.get(DRAFT_URL)).status_code == 404
