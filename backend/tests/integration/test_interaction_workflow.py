from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest
from pydantic import BaseModel

from backend.test_helpers.architecture_resources import publication_resources
from backend.test_helpers.data_flows import DAILY_FLOW
from backend.test_helpers.interaction_api import (
    InteractionAPI,
    accepted_source,
    interaction_seed,
    prepare_interaction_api,
    reviewed_command,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.data_models import ModelData
from solution_architect_ai.application.models.inbound.diagram_models import (
    DraftDiagramSource,
    ModelView,
)
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_public_interaction_lifecycle_and_interface_edit_are_durable_pinned_and_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed: ArchitectureModel
    command: StartProposal
    response: DesignResponse
    seed, command, response = interaction_seed()
    async with (
        publication_resources(tmp_path, monkeypatch, seed=seed) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        api: InteractionAPI = await prepare_interaction_api(
            resources, client, seed, command, response
        )

        async def invoke[T: BaseModel](
            model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
        ) -> StructuredResponse[T]:
            return await api.boundary.invoke(model, request, schema)

        monkeypatch.setattr(LangChainStructuredModel, "invoke", invoke)
        source: DraftDiagramSource = DraftDiagramSource(
            version=api.blueprint.expected_version, digest=api.blueprint.expected_digest
        )
        head: str = await resources.repository.read_head(
            resources.scope, resources.binding.branch_ref or ""
        )
        await assert_rejection_preserves_snapshot(api, source)
        accepted: ProposalView = await accept_first_call_and_reject_stale_sibling(api, source)
        await assert_durable_interface_edit(api, accepted_source(accepted))
        assert (await api.calls(source)).interactions == ()
        assert (await resources.drafts.get()).version == source.version + 2
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == head
        )
        other: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Other interaction task"},
        )
        assert other.status_code == 201
        denied: httpx.Response = await client.get(
            f"/api/tasks/{other.json()['task_id']}/proposals/{accepted.proposal_id}"
        )
        assert denied.status_code == 404
        assert api.boundary.calls == 4


async def assert_rejection_preserves_snapshot(
    api: InteractionAPI, source: DraftDiagramSource
) -> None:
    before: DraftView = await api.resources.drafts.get()
    ready: ProposalView = await api.start(source)
    assert ready.diff
    command: ProposalCommand = reviewed_command(ready)
    first: httpx.Response = await api.decide(ready, "reject", command)
    assert first.json()["status"] == "rejected"
    assert (await api.decide(ready, "reject", command)).json() == first.json()
    assert await api.resources.drafts.get() == before
    assert (await api.calls(source)).interactions == ()


async def accept_first_call_and_reject_stale_sibling(
    api: InteractionAPI, source: DraftDiagramSource
) -> ProposalView:
    ready: ProposalView = await api.start(source)
    sibling: ProposalView = await api.start(source)
    command: ProposalCommand = reviewed_command(ready)
    accepted: ProposalView = ProposalView.model_validate(
        (await api.decide(ready, "accept", command)).json()
    )
    assert accepted.status == "accepted"
    assert accepted.accepted_version == source.version + 1
    assert (await api.decide(ready, "accept", command)).json() == accepted.model_dump(mode="json")
    assert (await api.resources.drafts.get()).version == source.version + 1
    stale: ProposalView = ProposalView.model_validate(
        (await api.decide(sibling, "accept", reviewed_command(sibling))).json()
    )
    assert stale.status == "stale"
    assert stale.diff == sibling.diff
    assert stale.accepted_version is None
    return accepted


async def assert_durable_interface_edit(api: InteractionAPI, source: DraftDiagramSource) -> None:
    before: ModelInteractions = await api.calls(source)
    assert len(before.interactions) == 1
    assert before.interactions[0].interface is not None
    update: ProposalView = await api.start(
        source,
        subject_id=before.interactions[0].interface.id,
        view_id=before.interactions[0].usages[0].view_id,
    )
    assert update.interaction_subject_id == before.interactions[0].interface.id
    assert any("8443" in (item.after or "") for item in update.diff)
    command: ProposalCommand = reviewed_command(update)
    accepted: ProposalView = ProposalView.model_validate(
        (await api.decide(update, "accept", command)).json()
    )
    assert accepted.accepted_version == source.version + 1
    assert accepted.status == "accepted"
    assert (await api.decide(update, "accept", command)).json() == accepted.model_dump(mode="json")
    current: ModelInteractions = await api.calls(accepted_source(accepted))
    assert current.interactions[0].id == before.interactions[0].id
    assert current.interactions[0].port == "8443"
    assert current.interactions[0].flows[0].id == before.interactions[0].flows[0].id
    assert await api.calls(source) == before
    await assert_linked_projections(api, source, accepted_source(accepted), current)


async def assert_linked_projections(
    api: InteractionAPI,
    old: DraftDiagramSource,
    source: DraftDiagramSource,
    current: ModelInteractions,
) -> None:
    original: httpx.Response = await api.client.post(
        api.root + "/model-data", json=old.model_dump(mode="json")
    )
    updated: httpx.Response = await api.client.post(
        api.root + "/model-data", json=source.model_dump(mode="json")
    )
    before: ModelData = ModelData.model_validate(original.json())
    after: ModelData = ModelData.model_validate(updated.json())
    assert next(item for item in after.flows if item.id == DAILY_FLOW) == next(
        item for item in before.flows if item.id == DAILY_FLOW
    )
    assert [
        item for item in after.flows if item.interaction_id == current.interactions[0].id
    ] == list(current.interactions[0].flows)
    assert current.interactions[0].interface is not None
    assert current.interactions[0].flows[0].interface is not None
    assert current.interactions[0].flows[0].interface.id == current.interactions[0].interface.id
    assert current.interactions[0].flows[0].interface.name == "Справочник HTTPS 8443"
    diagram: httpx.Response = await api.client.post(
        api.root + "/model-view",
        json={
            "source": source.model_dump(mode="json"),
            "view_id": str(current.interactions[0].usages[0].view_id),
        },
    )
    assert diagram.status_code == 200, diagram.text
    rendered: ModelView = ModelView.model_validate(diagram.json())
    assert "HTTPS/8443" in rendered.projection.edges[0].label
    assert (rendered.projection.edges[0].source_id, rendered.projection.edges[0].target_id) == (
        current.interactions[0].initiator.id,
        current.interactions[0].receiver.id,
    )
