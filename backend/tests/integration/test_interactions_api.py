from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.acceptance_case import acceptance_resources
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.data_models import InteractionRow, ModelData
from solution_architect_ai.application.models.inbound.diagram_models import (
    DraftDiagramSource,
    ModelView,
)
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalView,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_interaction_acceptance_is_durable_idempotent_and_a03_a05_share_one_pinned_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with acceptance_resources(tmp_path, monkeypatch, interactions=True) as case:
        root: str = f"/api/tasks/{case.resources.binding.task_id}"
        command: ProposalCommand = case.command()
        head: str | None = case.resources.binding.head_sha
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
        ) as client:
            before: DraftDiagramSource = DraftDiagramSource(
                version=1, digest=case.record.view.base_digest
            )
            empty: httpx.Response = await client.post(
                root + "/model-interactions", json=before.model_dump(mode="json")
            )
            assert empty.status_code == 200, empty.text
            assert ModelInteractions.model_validate(empty.json()).interactions == ()
            accepted: ProposalView = await case.accept(command)
            assert accepted.status == "accepted", accepted.diagnostics
            assert accepted.design_scope == "interactions"
            assert accepted.accepted_version == 2
            assert accepted.accepted_digest == case.record.view.candidate_digest
            assert await case.accept(command) == accepted
            await case.assert_durable(2, "accepted")
            assert accepted.accepted_digest is not None
            source: DraftDiagramSource = DraftDiagramSource(
                version=2, digest=accepted.accepted_digest
            )
            result: httpx.Response = await client.post(
                root + "/model-interactions", json=source.model_dump(mode="json")
            )
            assert result.status_code == 200, result.text
            calls: ModelInteractions = ModelInteractions.model_validate(result.json())
            assert len(calls.interactions) == 1
            call: InteractionRow = calls.interactions[0]
            assert (call.initiator.name, call.receiver.name, call.protocol, call.port) == (
                "Загрузчик",
                "Система учёта",
                "HTTPS",
                "443",
            )
            await assert_pinned_interaction_projection(client, root, before, source, call, empty)
            assert (
                await case.resources.repository.read_head(
                    case.resources.scope, case.resources.binding.branch_ref or ""
                )
                == head
            )


async def assert_pinned_interaction_projection(
    client: httpx.AsyncClient,
    root: str,
    before: DraftDiagramSource,
    source: DraftDiagramSource,
    call: InteractionRow,
    empty: httpx.Response,
) -> None:
    data_response: httpx.Response = await client.post(
        root + "/model-data", json=source.model_dump(mode="json")
    )
    data: ModelData = ModelData.model_validate(data_response.json())
    assert [flow for flow in data.flows if flow.interaction_id == call.id] == list(call.flows)
    assert (call.flows[0].source.id, call.flows[0].target.id) == (
        call.receiver.id,
        call.initiator.id,
    )
    diagram: httpx.Response = await client.post(
        root + "/model-view",
        json={
            "source": source.model_dump(mode="json"),
            "view_id": str(call.usages[0].view_id),
            "profile": "light-v1",
        },
    )
    assert diagram.status_code == 200, diagram.text
    rendered: ModelView = ModelView.model_validate(diagram.json())
    assert [
        (edge.entity_id, edge.source_id, edge.target_id) for edge in rendered.projection.edges
    ] == [(call.id, call.initiator.id, call.receiver.id)]
    assert "http://www.w3.org/2000/svg" in rendered.svg
    exported: httpx.Response = await client.post(
        root + "/model-interactions/export", json=source.model_dump(mode="json")
    )
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == (
        "attachment; filename=\"interactions.html\"; filename*=UTF-8''interactions.html"
    )
    assert "sandbox" in exported.headers["content-security-policy"]
    assert "Система учёта → Загрузчик" in exported.text
    assert (
        await client.post(root + "/model-interactions", json=before.model_dump(mode="json"))
    ).json() == empty.json()
    wrong: httpx.Response = await client.post(
        root + "/model-interactions",
        json={"kind": "draft", "version": 2, "digest": "0" * 64},
    )
    assert wrong.status_code == 409
    assert wrong.json()["code"] == "diagram_digest_mismatch"
    denied: httpx.Response = await client.post(
        f"/api/tasks/{uuid4()}/model-interactions", json=source.model_dump(mode="json")
    )
    assert denied.status_code == 404


async def test_stale_interaction_base_never_appends_the_old_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with acceptance_resources(tmp_path, monkeypatch, interactions=True) as case:
        assert case.preflight.base.model is not None
        draft: DraftView = await case.resources.save_model(
            replace(case.preflight.base.model, name="A newer edit"), 1
        )
        assert draft.version == 2
        stale: ProposalView = await case.accept(case.command())
        assert stale.status == "stale"
        assert stale.accepted_version is None
        assert stale.diff == case.record.view.diff
        await case.assert_durable(2, "stale")
