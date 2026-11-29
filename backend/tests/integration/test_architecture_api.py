import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from backend.test_helpers.postgres_isolation import isolated_test_database
from solution_architect_ai.application.models.architecture_dto import (
    DraftView,
    ViewProjection,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.codec import encode_model
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/pr4a/reporting-draft.json"
URL: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"


@pytest.fixture(name="database")
async def architecture_database(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[str]:
    settings: Settings = bootstrap()
    database: str
    async with isolated_test_database(settings.database) as database:
        monkeypatch.setenv("SAA_DATABASE__DATABASE", database)
        yield database


@pytest.fixture(name="client")
async def architecture_client(database: str) -> AsyncIterator[httpx.AsyncClient]:
    assert database.endswith("_test")
    app: FastAPI = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http_client,
    ):
        yield http_client


async def import_reference(client: httpx.AsyncClient, version: int = 0) -> DraftView:
    model: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    model["workspace_id"] = str(bootstrap().local_actor.workspace_id)
    response: httpx.Response = await client.put(
        URL, json={"expected_version": version, "model_json": json.dumps(model, ensure_ascii=False)}
    )
    assert response.status_code == 200, response.text
    draft: DraftView = DraftView.model_validate_json(response.content)
    assert draft.validation.valid
    return draft


async def test_saved_shared_object_two_projections_and_independent_layout(
    client: httpx.AsyncClient,
) -> None:
    initial: DraftView = await import_reference(client)
    assert initial.model is not None
    shared_id: UUID = next(
        item.id for item in initial.model.objects if item.name == "Система корпоративного доступа"
    )
    first_view: UUID = initial.model.views[0].id
    second_view: UUID = initial.model.views[1].id
    first_node: UUID = next(
        node.id for node in initial.model.views[0].nodes if node.object_id == shared_id
    )
    before_second: httpx.Response = await client.get(f"{URL}/views/{second_view}")
    edited: httpx.Response = await client.post(
        f"{URL}/commands",
        json={
            "expected_version": initial.version,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(shared_id),
                    "name": "Корпоративный доступ",
                },
                {
                    "kind": "move_view_node",
                    "view_id": str(first_view),
                    "node_id": str(first_node),
                    "x": 99,
                    "y": 101,
                },
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    reopened: DraftView = DraftView.model_validate_json((await client.get(URL)).content)
    assert reopened.version == initial.version + 1
    assert reopened.validation.valid
    assert reopened.model is not None
    assert reopened.model.relationships == initial.model.relationships
    assert reopened.model.folders == initial.model.folders
    assert reopened.model.tree_order == initial.model.tree_order
    view_id: UUID
    for view_id in (first_view, second_view):
        projection: ViewProjection = ViewProjection.model_validate_json(
            (await client.get(f"{URL}/views/{view_id}")).content
        )
        assert (
            next(node for node in projection.nodes if node.object_id == shared_id).name
            == "Корпоративный доступ"
        )
    second_after: ViewProjection = ViewProjection.model_validate_json(
        (await client.get(f"{URL}/views/{second_view}")).content
    )
    assert second_after.view == ViewProjection.model_validate_json(before_second.content).view
    assert (await client.get(f"{URL}/revisions/{initial.version}")).status_code == 200
    again: httpx.Response = await client.put(
        URL, json={"expected_version": reopened.version, "model_json": reopened.canonical_json}
    )
    assert again.status_code == 200
    assert DraftView.model_validate_json(again.content).canonical_json == reopened.canonical_json


async def test_invalid_relationship_is_saved_reopened_repaired_and_valid_revision_survives(
    client: httpx.AsyncClient,
) -> None:
    initial: DraftView = await import_reference(client)
    assert initial.model is not None
    relation_id: UUID = uuid4()
    source_id: UUID = initial.model.objects[0].id
    missing_id: UUID = uuid4()
    response: httpx.Response = await client.post(
        f"{URL}/commands",
        json={
            "expected_version": initial.version,
            "commands": [
                {
                    "kind": "put_relationship",
                    "relationship": {
                        "id": str(relation_id),
                        "name": "Ошибочная связь",
                        "kind": "association",
                        "source_id": str(source_id),
                        "target_id": str(missing_id),
                        "provenance": {"kind": "manual", "author": "Архитектор"},
                    },
                }
            ],
        },
    )
    assert response.status_code == 200, response.text
    invalid: DraftView = DraftView.model_validate_json((await client.get(URL)).content)
    assert not invalid.validation.valid
    assert any(
        issue.entity_id == relation_id
        and issue.field == "target_id"
        and issue.code == "missing_reference"
        and str(missing_id) in issue.message
        for issue in invalid.validation.issues
    )
    last_valid: DraftView = DraftView.model_validate_json(
        (await client.get(f"{URL}/last-valid")).content
    )
    assert last_valid.canonical_json == initial.canonical_json
    repaired: httpx.Response = await client.post(
        f"{URL}/commands",
        json={
            "expected_version": invalid.version,
            "commands": [
                {
                    "kind": "set_relationship_target",
                    "relationship_id": str(relation_id),
                    "target_id": str(source_id),
                }
            ],
        },
    )
    assert repaired.status_code == 200
    assert DraftView.model_validate_json(repaired.content).validation.valid
    assert (
        DraftView.model_validate_json(
            (await client.get(f"{URL}/revisions/{invalid.version}")).content
        ).validation.valid
        is False
    )


async def test_duplicate_id_and_missing_required_field_survive_reopen(
    client: httpx.AsyncClient,
) -> None:
    initial: DraftView = await import_reference(client)
    assert initial.model is not None
    duplicate_json: str = encode_model(
        replace(initial.model, objects=(*initial.model.objects, initial.model.objects[0]))
    )
    duplicate_response: httpx.Response = await client.put(
        URL, json={"expected_version": initial.version, "model_json": duplicate_json}
    )
    assert duplicate_response.status_code == 200
    duplicate: DraftView = DraftView.model_validate_json((await client.get(URL)).content)
    assert any(
        issue.code == "duplicate_id" and issue.entity_id == initial.model.objects[0].id
        for issue in duplicate.validation.issues
    )
    assert duplicate.last_valid_version == initial.version
    assert initial.canonical_json is not None
    missing_name: str = initial.canonical_json.replace(
        '"name": "Система формирования отчётности",', "", 1
    )
    response: httpx.Response = await client.put(
        URL, json={"expected_version": duplicate.version, "model_json": missing_name}
    )
    assert response.status_code == 200
    missing: DraftView = DraftView.model_validate_json((await client.get(URL)).content)
    assert missing.model is None
    assert any(issue.field == "name" for issue in missing.validation.issues)
    assert (
        DraftView.model_validate_json(
            (await client.get(f"{URL}/last-valid")).content
        ).canonical_json
        == initial.canonical_json
    )


async def test_absent_draft_unrestorable_input_and_atomic_commands(
    client: httpx.AsyncClient,
) -> None:
    assert (await client.get(URL)).status_code == 404
    assert (await client.get(f"{URL}/last-valid")).status_code == 404
    response: httpx.Response = await client.put(
        URL, json={"expected_version": 0, "model_json": "{"}
    )
    assert response.status_code == 200
    assert (await client.get(f"{URL}/last-valid")).status_code == 404
    assert (await client.get(f"{URL}/views/{uuid4()}")).status_code == 409
    command: dict[str, object] = {
        "expected_version": 1,
        "commands": [{"kind": "rename_object", "object_id": str(uuid4()), "name": "Missing"}],
    }
    assert (await client.post(f"{URL}/commands", json=command)).status_code == 409
    initial: DraftView = await import_reference(client, 1)
    assert initial.model is not None
    before: str | None = initial.canonical_json
    response = await client.post(
        f"{URL}/commands",
        json={
            "expected_version": initial.version,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(initial.model.objects[0].id),
                    "name": "Should roll back",
                },
                {"kind": "rename_object", "object_id": str(uuid4()), "name": "Missing"},
            ],
        },
    )
    assert response.status_code == 409
    assert DraftView.model_validate_json((await client.get(URL)).content).canonical_json == before
    assert (await client.get(f"{URL}/revisions/999999")).status_code == 404
    assert (await client.get(f"{URL}/views/{uuid4()}")).status_code == 404


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("{", "invalid_json"),
        ("{\x00", "invalid_json"),
        ('{"schema_version":"1.0"}', "invalid_shape"),
        ('{"schema_version":"99"}', "unsupported_version"),
        ('{"schema_version":[]}', "unsupported_version"),
        ('{"schema_version":{}}', "unsupported_version"),
        ('{"schema_version":"1.0","schema_version":"1.0"}', "duplicate_key"),
    ],
)
async def test_bad_input_is_durable_without_losing_last_valid(
    client: httpx.AsyncClient, raw: str, code: str
) -> None:
    initial: DraftView = await import_reference(client)
    result: httpx.Response = await client.put(
        URL, json={"expected_version": initial.version, "model_json": raw}
    )
    assert result.status_code == 200
    reopened: DraftView = DraftView.model_validate_json((await client.get(URL)).content)
    assert reopened.raw_json == raw
    assert reopened.validation.issues[0].code == code
    assert reopened.last_valid_version == initial.version
    assert (
        DraftView.model_validate_json(
            (await client.get(f"{URL}/last-valid")).content
        ).canonical_json
        == initial.canonical_json
    )
    malformed_envelope: httpx.Response = await client.put(
        URL, content="{", headers={"Content-Type": "application/json"}
    )
    assert malformed_envelope.status_code == 422


async def test_validation_is_pinned_to_saved_revision(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    initial: DraftView = await import_reference(client)

    def changed_validator(_model: ArchitectureModel) -> ValidationResult:
        return ValidationResult((ValidationIssue("new_rule", None, "name", "Rule added later"),))

    monkeypatch.setattr(
        "solution_architect_ai.persistence.architecture.codec.validate_model", changed_validator
    )
    reopened: DraftView = DraftView.model_validate_json(
        (await client.get(f"{URL}/revisions/{initial.version}")).content
    )
    assert reopened.validation == initial.validation
    assert DraftView.model_validate_json(
        (await client.get(f"{URL}/last-valid")).content
    ).validation.valid


async def test_nested_nonfinite_command_is_rejected_without_mutation(
    client: httpx.AsyncClient,
) -> None:
    initial: DraftView = await import_reference(client)
    view: dict[str, object] = json.loads(initial.canonical_json or "{}")["views"][0]
    view["scale"] = "Infinity"
    response: httpx.Response = await client.post(
        f"{URL}/commands",
        json={
            "expected_version": initial.version,
            "commands": [{"kind": "put_view", "view": view}],
        },
    )
    assert response.status_code == 422
    assert DraftView.model_validate_json((await client.get(URL)).content).version == initial.version


async def test_optimistic_version_scope_and_author_permissions(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    initial: DraftView = await import_reference(client)
    payload: dict[str, object] = {
        "expected_version": initial.version,
        "model_json": initial.canonical_json,
    }
    results: list[httpx.Response] = list(
        await asyncio.gather(client.put(URL, json=payload), client.put(URL, json=payload))
    )
    assert sorted(result.status_code for result in results) == [200, 409]
    assert (await client.get(f"/api/tasks/{uuid4()}/architecture-draft")).status_code == 404
    monkeypatch.setenv("SAA_LOCAL_ACTOR__CAN_WRITE", "false")
    read_only: FastAPI = create_app()
    async with (
        read_only.router.lifespan_context(read_only),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=read_only), base_url="http://test"
        ) as reader,
    ):
        assert (
            DraftView.model_validate_json((await reader.get(URL)).content).version
            == initial.version + 1
        )
        denied: httpx.Response = await reader.put(
            URL, json={"expected_version": initial.version + 1, "model_json": "{}"}
        )
        assert denied.status_code == 403
