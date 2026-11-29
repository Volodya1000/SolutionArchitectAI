import json
from collections.abc import AsyncGenerator
from dataclasses import replace
from typing import Final, Literal
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.test_helpers.postgres_isolation import isolated_test_database
from solution_architect_ai.application.models.analysis_models import RequirementInput
from solution_architect_ai.application.models.clarification_models import ActorContext
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.di.providers import database_url
from solution_architect_ai.domain.architecture.checks import CheckOutcome, CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    Approval,
    ApprovalStatus,
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model
from solution_architect_ai.persistence.architecture.models import (
    RequirementRevisionRow,
    RuleRevisionRow,
)
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
URL: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"


@pytest.fixture(name="client")
async def import_client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[httpx.AsyncClient]:
    database: str
    async with isolated_test_database(bootstrap().database) as database:
        monkeypatch.setenv("SAA_DATABASE__DATABASE", database)
        app: FastAPI = create_app()
        client: httpx.AsyncClient
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            yield client


def checked_model() -> ArchitectureModel:
    workspace_id: UUID | None = bootstrap().local_actor.workspace_id
    assert workspace_id is not None
    object_id: UUID = uuid4()
    other_id: UUID = uuid4()
    check_id: UUID = uuid4()
    independent_check_id: UUID = uuid4()
    return ArchitectureModel(
        workspace_id,
        "Test",
        objects=(
            ArchitectureObject(
                object_id,
                "Shared",
                ObjectKind.SYSTEM,
                Provenance("manual", "Architect"),
                quality=Quality(QualityStatus.CONFIRMED, "Existing result", (check_id,), "a" * 64),
                approval=Approval(ApprovalStatus.APPROVED, "Earlier human input", "a" * 64),
            ),
            ArchitectureObject(
                other_id,
                "Independent",
                ObjectKind.SYSTEM,
                Provenance("manual", "Architect"),
                quality=Quality(
                    QualityStatus.CONFIRMED, "Independent result", (independent_check_id,), "b" * 64
                ),
            ),
        ),
        checks=(
            CheckResult(
                check_id,
                "Shared subject",
                "Earlier basis",
                CheckOutcome.PASSED,
                "Retain evidence",
                subject_refs=(SubjectRef(SubjectKind.OBJECT, object_id),),
                input_digest="a" * 64,
                validator_id="example",
                validator_version="1",
                freshness=Freshness.CURRENT,
            ),
            CheckResult(
                independent_check_id,
                "Independent subject",
                "Other basis",
                CheckOutcome.PASSED,
                "Independent evidence",
                subject_refs=(SubjectRef(SubjectKind.OBJECT, other_id),),
                input_digest="b" * 64,
                validator_id="example",
                validator_version="1",
                freshness=Freshness.CURRENT,
            ),
        ),
    )


async def test_import_cannot_keep_fresh_derived_results_after_renaming_inputs(
    client: httpx.AsyncClient,
) -> None:
    original: ArchitectureModel = checked_model()
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine, expire_on_commit=False
        )
        session: AsyncSession
        async with sessions() as session, session.begin():
            store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
                session, actor=ActorContext.local(DEFAULT_TASK_ID)
            )
            await store.append(
                DEFAULT_TASK_ID,
                0,
                encode_model(original),
                encode_model(original),
                validation=validate_model(original),
            )
    finally:
        await engine.dispose()
    candidate: ArchitectureModel = replace(
        original, objects=(replace(original.objects[0], name="Changed"), original.objects[1])
    )
    raw: str = encode_model(candidate)
    response: httpx.Response = await client.put(
        URL, json={"expected_version": 1, "model_json": raw}
    )
    assert response.status_code == 200, response.text
    effective: ArchitectureModel | None = decode_model(response.json()["canonical_json"]).model
    assert effective is not None
    changed: ArchitectureObject = next(
        item for item in effective.objects if item.id == original.objects[0].id
    )
    assert changed.quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.approval.status == ApprovalStatus.STALE
    assert (
        next(item for item in effective.checks if item.id == original.checks[0].id).freshness
        == Freshness.STALE
    )
    assert (
        next(item for item in effective.checks if item.id == original.checks[0].id).details
        == "Retain evidence"
    )
    assert (
        next(item for item in effective.objects if item.id == original.objects[1].id)
        == original.objects[1]
    )
    assert (
        next(item for item in effective.checks if item.id == original.checks[1].id)
        == original.checks[1]
    )
    assert response.json()["raw_json"] == raw
    assert (
        response.json()["model"]["checks"]
        == json.loads(response.json()["canonical_json"])["checks"]
    )
    old: httpx.Response = await client.get(URL + "/revisions/1")
    assert old.json()["canonical_json"] == encode_model(original)


async def test_first_import_does_not_grant_runtime_success_or_approval(
    client: httpx.AsyncClient,
) -> None:
    original: ArchitectureModel = checked_model()
    response: httpx.Response = await client.put(
        URL, json={"expected_version": 0, "model_json": encode_model(original)}
    )
    assert response.status_code == 200, response.text
    model: ArchitectureModel | None = decode_model(response.json()["canonical_json"]).model
    assert model is not None
    assert all(item.freshness == Freshness.STALE for item in model.checks)
    assert all(item.quality.status == QualityStatus.NEEDS_REVIEW for item in model.objects)
    assert (
        next(item for item in model.objects if item.id == original.objects[0].id).approval.status
        == ApprovalStatus.STALE
    )


@pytest.mark.parametrize("entity_kind", ["requirement", "rule"])
async def test_full_import_registers_immutable_manual_identity(
    client: httpx.AsyncClient, entity_kind: Literal["requirement", "rule"]
) -> None:
    model: ArchitectureModel = checked_model()
    identifier: UUID = uuid4()
    if entity_kind == "requirement":
        record: Requirement = Requirement(
            identifier,
            1,
            "MANUAL-1",
            RequirementCategory.FUNCTIONAL,
            "Original",
            "First text",
            "needs_review",
        )
        model = replace(model, requirements=(record,))
        changed: ArchitectureModel = replace(
            model, requirements=(replace(record, normalized_text="Second text"),)
        )
    else:
        rule: ArchitectureRule = ArchitectureRule(
            identifier, 1, "RULE-1", "First text", "Rule", True
        )
        model = replace(model, rules=(rule,))
        changed = replace(model, rules=(replace(rule, text="Second text"),))
    initial: httpx.Response = await client.put(
        URL, json={"expected_version": 0, "model_json": encode_model(model)}
    )
    assert initial.status_code == 200
    assert initial.json()["validation"]["valid"]
    imported: httpx.Response = await client.put(
        URL, json={"expected_version": 1, "model_json": encode_model(changed)}
    )
    assert imported.status_code == 200
    assert not imported.json()["validation"]["valid"]
    assert imported.json()["last_valid_version"] == 1
    assert any(
        issue["code"] == "registered_revision_conflict" and issue["entity_id"] == str(identifier)
        for issue in imported.json()["validation"]["issues"]
    )
    if entity_kind == "requirement":
        updated: ArchitectureModel = replace(
            changed, requirements=tuple(replace(item, revision=2) for item in changed.requirements)
        )
    else:
        updated = replace(changed, rules=tuple(replace(item, revision=2) for item in changed.rules))
    expected_version: int
    candidate: ArchitectureModel
    for expected_version, candidate in ((2, updated), (3, updated), (4, model)):
        imported = await client.put(
            URL, json={"expected_version": expected_version, "model_json": encode_model(candidate)}
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["validation"]["valid"], imported.text
    assert await registered_revisions(identifier, entity_kind) == [1, 2]


async def test_domain_command_cannot_promote_registered_revision_collision(
    client: httpx.AsyncClient,
) -> None:
    model: ArchitectureModel = checked_model()
    workspace_id: UUID = model.workspace_id
    requirement_input: RequirementInput = RequirementInput(
        uuid4(),
        "R-1",
        RequirementCategory.FUNCTIONAL,
        "Original",
        "Registered text",
        "needs_review",
    )
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine, expire_on_commit=False
        )
        session: AsyncSession
        async with sessions() as session, session.begin():
            store: SqlAlchemyArchitectureStore = SqlAlchemyArchitectureStore(
                session, actor=ActorContext.local(DEFAULT_TASK_ID)
            )
            registered: Requirement = await store.register_requirement_revision(
                workspace_id, requirement_input
            )
    finally:
        await engine.dispose()
    first: httpx.Response = await client.put(
        URL, json={"expected_version": 0, "model_json": encode_model(model)}
    )
    assert first.json()["validation"]["valid"]
    forged: ArchitectureModel = replace(
        model, requirements=(replace(registered, normalized_text="Forged text"),)
    )
    imported: httpx.Response = await client.put(
        URL, json={"expected_version": 1, "model_json": encode_model(forged)}
    )
    assert not imported.json()["validation"]["valid"]
    edited: httpx.Response = await client.post(
        URL + "/commands",
        json={
            "expected_version": 2,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(model.objects[0].id),
                    "name": "Unrelated rename",
                }
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    assert not edited.json()["validation"]["valid"]
    assert edited.json()["last_valid_version"] == 1
    assert any(
        issue["code"] == "registered_revision_conflict"
        for issue in edited.json()["validation"]["issues"]
    )


async def registered_revisions(
    identifier: UUID, entity_kind: Literal["requirement", "rule"]
) -> list[int]:
    engine: AsyncEngine = create_async_engine(database_url(bootstrap()))
    try:
        connection: AsyncConnection
        async with engine.connect() as connection:
            query: Select[int] = (
                select(RequirementRevisionRow.revision)
                .where(RequirementRevisionRow.requirement_id == identifier)
                .order_by(RequirementRevisionRow.revision)
                if entity_kind == "requirement"
                else select(RuleRevisionRow.revision)
                .where(RuleRevisionRow.rule_id == identifier)
                .order_by(RuleRevisionRow.revision)
            )
            return list(await connection.scalars(query))
    finally:
        await engine.dispose()
