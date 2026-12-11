from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.acceptance_case import acceptance_resources
from backend.test_helpers.architecture_resources import publication_resources
from backend.test_helpers.data_flows import DAILY_FLOW, DATA, REFERENCE_FLOW, data_model
from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.data_models import ModelData
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DraftDiagramSource,
    GitDiagramSource,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalView,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Relationship
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from tools.diagram_demo_model import demo_model

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_selected_draft_data_and_export_are_immutable_digest_checked_and_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        model: ArchitectureModel = data_model(
            demo_model(resources.scope.workspace_id, resources.binding.task_id)
        )
        await resources.save_model(model, 0)
        root: str = f"/api/tasks/{resources.binding.task_id}"
        choices: tuple[DiagramChoice, ...] = tuple(
            DiagramChoice.model_validate(item)
            for item in (await client.get(root + "/diagram-sources")).json()
        )
        source: DraftDiagramSource = next(
            choice.source for choice in choices if isinstance(choice.source, DraftDiagramSource)
        )
        response: httpx.Response = await client.post(
            root + "/model-data", json=source.model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        data: ModelData = ModelData.model_validate(response.json())
        assert data.source == source
        assert [flow.id for flow in data.flows] == [DAILY_FLOW, REFERENCE_FLOW]
        assert data.flows[0].source.name == "Сервис отчётности"
        assert data.flows[0].target.name == "Хранилище отчётов"
        assert [item.id for item in data.flows[0].data_sets] == [DATA]
        before: object = (await client.get(root + "/architecture")).json()
        exported: httpx.Response = await client.post(
            root + "/model-data/export", json=source.model_dump(mode="json")
        )
        assert exported.status_code == 200, exported.text
        assert exported.headers["content-disposition"] == (
            "attachment; filename=\"data.html\"; filename*=UTF-8''data.html"
        )
        assert exported.headers["content-type"] == "text/html; charset=utf-8"
        assert exported.headers["cache-control"] == "private, no-store"
        assert exported.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in exported.headers["content-security-policy"]
        assert f'data-relation-id="{REFERENCE_FLOW}"' in exported.text
        assert (await client.get(root + "/architecture")).json() == before
        renamed: httpx.Response = await client.post(
            root + "/architecture-draft/commands",
            json={
                "expected_version": 1,
                "commands": [
                    {
                        "kind": "rename_object",
                        "object_id": str(DATA),
                        "name": "Data of a later revision",
                    }
                ],
            },
        )
        assert renamed.status_code == 200, renamed.text
        after_edit: object = (await client.get(root + "/architecture")).json()
        assert (
            await client.post(root + "/model-data", json=source.model_dump(mode="json"))
        ).json() == response.json()
        assert (
            await client.post(root + "/model-data/export", json=source.model_dump(mode="json"))
        ).content == exported.content
        assert (await client.get(root + "/architecture")).json() == after_edit
        wrong_digest: httpx.Response = await client.post(
            root + "/model-data",
            json={"kind": "draft", "version": source.version, "digest": "0" * 64},
        )
        assert wrong_digest.status_code == 409
        assert wrong_digest.json()["code"] == "diagram_digest_mismatch"


async def test_full_sha_data_is_authorized_by_task_and_requires_no_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed: ArchitectureModel = demo_model(
        UUID("10000000-0000-4000-8000-000000000004"), DEFAULT_TASK_ID
    )
    async with (
        publication_resources(tmp_path, monkeypatch, seed=seed) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        root: str = f"/api/tasks/{resources.binding.task_id}"
        assert resources.binding.base_main_sha is not None
        source: GitDiagramSource = GitDiagramSource(sha=resources.binding.base_main_sha)
        response: httpx.Response = await client.post(
            root + "/model-data", json=source.model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        assert ModelData.model_validate(response.json()).source == source
        assert (await client.get(root + "/architecture-draft")).status_code == 404
        other: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Other data task"},
        )
        assert other.status_code == 201, other.text
        denied: httpx.Response = await client.post(
            f"/api/tasks/{other.json()['task_id']}/model-data", json=source.model_dump(mode="json")
        )
        assert denied.status_code == 404
        denied_export: httpx.Response = await client.post(
            f"/api/tasks/{other.json()['task_id']}/model-data/export",
            json=source.model_dump(mode="json"),
        )
        assert denied_export.status_code == 404


async def test_data_proposal_acceptance_is_atomic_durable_idempotent_and_separate_from_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with acceptance_resources(tmp_path, monkeypatch, data_flows=True) as case:
        command: ProposalCommand = case.command()
        head: str | None = case.resources.binding.head_sha
        accepted: ProposalView = await case.accept(command)
        assert accepted.design_scope == "data_flows"
        assert accepted.status == "accepted", (accepted.diagnostics, accepted.stale_base)
        assert accepted.accepted_version == 2
        assert accepted.accepted_digest == case.record.view.candidate_digest
        assert await case.accept(command) == accepted
        await case.assert_durable(2, "accepted")
        draft: DraftView = await case.resources.drafts.get(2)
        assert draft.canonical_json == case.record.candidate_json
        assert draft.model is not None
        reference: Relationship = next(
            item for item in draft.model.relationships if item.id == REFERENCE_FLOW
        )
        assert attribute_text(reference.attributes, "transfer_window") == "08:00-09:00"
        assert (
            next(item for item in draft.model.relationships if item.id == DAILY_FLOW).revision == 1
        )
        assert (
            await case.resources.repository.read_head(
                case.resources.scope, case.resources.binding.branch_ref or ""
            )
            == head
        )
