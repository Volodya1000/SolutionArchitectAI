from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path
from typing import Final, Literal
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import URL, func, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from backend.test_helpers.reporting_model import reporting_model_server
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.outbound.analysis_models import RuleInput
from solution_architect_ai.config.settings import Settings, load_settings
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.persistence.architecture.codec import encode_model
from solution_architect_ai.persistence.architecture.models import (
    AnalysisBindingRow,
    AnalysisImportRow,
    AnalysisRequirementMappingRow,
    RequirementRevisionRow,
    RuleRevisionRow,
)
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
TASK: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")
DRAFT_URL: Final[str] = f"/api/tasks/{TASK}/architecture-draft"


@pytest.fixture(name="client")
async def merge_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[httpx.AsyncClient]:
    endpoint: str
    async with reporting_model_server() as endpoint:
        monkeypatch.setenv("SAA_MODE", "test")
        monkeypatch.setenv("SAA_STORAGE__ROOT", str(tmp_path / "files"))
        monkeypatch.setenv("SAA_GIT__ROOT", str(tmp_path / "git"))
        monkeypatch.setenv("SAA_LLM__BASE_URL", endpoint)
        monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
        monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "16384")
        monkeypatch.setenv("SAA_LLM__APPROXIMATE_CHARS_PER_TOKEN", "1")
        app: FastAPI = create_app()
        http_client: httpx.AsyncClient
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as http_client,
        ):
            yield http_client


@pytest.fixture(name="sessions")
async def merge_sessions() -> AsyncGenerator[async_sessionmaker[AsyncSession]]:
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


async def save_model(
    client: httpx.AsyncClient, model: ArchitectureModel, expected_version: int
) -> DraftView:
    response: httpx.Response = await client.put(
        DRAFT_URL, json={"expected_version": expected_version, "model_json": encode_model(model)}
    )
    assert response.status_code == 200, response.text[:300]
    return DraftView.model_validate_json(response.content)


async def test_source_fact_cannot_use_another_requirements_pin_via_historical_revision(
    client: httpx.AsyncClient,
) -> None:
    pin: SourcePin = SourcePin(uuid4(), uuid4(), uuid4(), "a" * 64, quote="Sales evidence")
    other_pin: SourcePin = SourcePin(uuid4(), uuid4(), uuid4(), "b" * 64, quote="Other evidence")
    pin = replace(
        pin,
        id=evidence_identity(
            pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
        ),
    )
    other_pin = replace(
        other_pin,
        id=evidence_identity(
            other_pin.document_id,
            other_pin.version_id,
            other_pin.sha256,
            other_pin.fragment_id,
            other_pin.locator,
            other_pin.quote,
        ),
    )
    requirement: Requirement = Requirement(
        uuid4(),
        1,
        None,
        RequirementCategory.DATA,
        "Sales retention",
        "Retain sales",
        "needs_review",
        evidence=(pin,),
    )
    other: Requirement = Requirement(
        uuid4(),
        1,
        None,
        RequirementCategory.DATA,
        "Other retention",
        "Retain other data",
        "needs_review",
        evidence=(other_pin,),
    )
    model: ArchitectureModel = ArchitectureModel(
        WORKSPACE, "Manual selection", sources=(pin, other_pin), requirements=(requirement, other)
    )
    assert (await save_model(client, model, 0)).validation.valid
    fact: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "Sales fact",
        ObjectKind.DATA,
        Provenance(
            "source_fact",
            "Architect",
            source_ids=(other_pin.id,),
            requirement_refs=(EntityRevision(requirement.id, 1),),
        ),
    )
    candidate: ArchitectureModel = replace(
        model,
        requirements=(
            replace(requirement, revision=2, normalized_text="Retain sales for 30 days"),
            other,
        ),
        objects=(fact,),
    )
    saved: DraftView = await save_model(client, candidate, 1)
    assert not saved.validation.valid
    assert any(issue.code == "fact_evidence_mismatch" for issue in saved.validation.issues)
    repaired: DraftView = await save_model(
        client,
        replace(
            candidate,
            objects=(replace(fact, provenance=replace(fact.provenance, source_ids=(pin.id,))),),
        ),
        saved.version,
    )
    assert repaired.validation.valid, repaired.validation
    assert repaired.model is not None
    assert repaired.model.objects[0].provenance.requirement_refs == (
        EntityRevision(requirement.id, 1),
    )
    assert (
        next(item.revision for item in repaired.model.requirements if item.id == requirement.id)
        == 2
    )


async def test_import_preserves_unrelated_manual_requirement_and_maps_only_selected_requirements(
    client: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    manual: Requirement = Requirement(
        uuid4(),
        1,
        "MANUAL-01",
        RequirementCategory.CONSTRAINT,
        "Manually retained constraint",
        "Keep the existing catalogue",
        "needs_review",
    )
    initial: DraftView = await save_model(
        client, ArchitectureModel(WORKSPACE, "Existing draft", requirements=(manual,)), 0
    )
    assert initial.validation.valid, initial.validation
    _version: DocumentVersionView
    extraction: ExtractionView
    _version, extraction = await complete_reporting_analysis(client)
    response: httpx.Response = await client.post(
        f"{DRAFT_URL}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 1,
            "run_id": str(extraction.id),
            "expected_cycle": 0,
            "expected_resume_version": 0,
        },
    )
    assert response.status_code == 200, response.text[:300]
    imported: DraftView = DraftView.model_validate_json(response.content)
    assert imported.model is not None
    assert imported.model.analysis is not None
    assert len(imported.model.requirements) == 12
    assert tuple(
        requirement for requirement in imported.model.requirements if requirement.id == manual.id
    ) == (manual,)
    expected: set[tuple[UUID, int]] = {
        (requirement.id, 1) for requirement in extraction.requirements
    }
    assert len(expected) == len(imported.model.analysis.requirement_refs) == 11
    assert {
        (reference.id, reference.revision) for reference in imported.model.analysis.requirement_refs
    } == expected
    session: AsyncSession
    async with sessions() as session:
        mapping: list[tuple[UUID, int]] = [
            (row.requirement_id, row.revision)
            for row in await session.scalars(
                select(AnalysisRequirementMappingRow).where(
                    AnalysisRequirementMappingRow.run_id == extraction.id
                )
            )
        ]
        assert len(mapping) == 11
        assert set(mapping) == expected


async def invalid_and_repaired_models(
    kind: Literal["dangling_relationship", "registered_rule_collision", "duplicate_object"],
    sessions: async_sessionmaker[AsyncSession],
) -> tuple[ArchitectureModel, ArchitectureModel]:
    valid: ArchitectureModel = ArchitectureModel(WORKSPACE, "Repairable draft")
    if kind == "duplicate_object":
        duplicate: ArchitectureObject = ArchitectureObject(
            uuid4(), "Retain both records", ObjectKind.DATA, Provenance("manual", "Architect")
        )
        return replace(valid, objects=(duplicate, duplicate)), replace(valid, objects=(duplicate,))
    if kind == "dangling_relationship":
        dangling: Relationship = Relationship(
            uuid4(),
            "Unresolved association",
            RelationshipKind.ASSOCIATION,
            uuid4(),
            uuid4(),
            Provenance("manual", "Architect"),
        )
        return replace(valid, relationships=(dangling,)), valid
    session: AsyncSession
    async with sessions() as session, session.begin():
        store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
            session, actor=ActorContext.local(TASK)
        )
        rule: ArchitectureRule = await store.register_rule_revision(
            WORKSPACE,
            RuleInput(uuid4(), "SEC-01", "Use protected transport", "Confidential channel", True),
        )
    return replace(valid, rules=(replace(rule, text="Substituted rule text"),)), replace(
        valid, rules=(rule,)
    )


@pytest.mark.parametrize(
    "kind", ["dangling_relationship", "registered_rule_collision", "duplicate_object"]
)
async def test_invalid_assembled_candidate_rolls_back_and_does_not_poison_cycle_binding(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    kind: Literal["dangling_relationship", "registered_rule_collision", "duplicate_object"],
) -> None:
    invalid_model: ArchitectureModel
    repaired_model: ArchitectureModel
    invalid_model, repaired_model = await invalid_and_repaired_models(kind, sessions)
    invalid: DraftView = await save_model(client, invalid_model, 0)
    assert not invalid.validation.valid
    _version: DocumentVersionView
    extraction: ExtractionView
    _version, extraction = await complete_reporting_analysis(client)
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": 1,
        "run_id": str(extraction.id),
        "expected_cycle": 0,
        "expected_resume_version": 0,
    }
    response: httpx.Response = await client.post(f"{DRAFT_URL}/import-analysis", json=command)
    assert response.status_code == 409, response.text[:300]
    assert response.json()["code"] == "analysis_model_invalid"
    current: httpx.Response = await client.get(DRAFT_URL)
    assert DraftView.model_validate_json(current.content) == invalid
    session: AsyncSession
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(AnalysisBindingRow)) == 0
        assert await session.scalar(select(func.count()).select_from(AnalysisImportRow)) == 0
        assert (
            await session.scalar(select(func.count()).select_from(AnalysisRequirementMappingRow))
            == 0
        )
        assert await session.scalar(select(func.count()).select_from(RequirementRevisionRow)) == 0
        assert list(await session.scalars(select(RuleRevisionRow.rule_id))) == (
            [repaired_model.rules[0].id] if repaired_model.rules else []
        )
    repaired: DraftView = await save_model(client, repaired_model, invalid.version)
    assert repaired.validation.valid, repaired.validation
    retried: httpx.Response = await client.post(
        f"{DRAFT_URL}/import-analysis", json={**command, "expected_version": repaired.version}
    )
    assert retried.status_code == 200, retried.text[:300]
    accepted: DraftView = DraftView.model_validate_json(retried.content)
    assert accepted.validation.valid, accepted.validation
    assert accepted.version == repaired.version + 1
