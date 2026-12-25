"""An uploaded document revision stales live measurements before the next model edit."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.data_flows import REFERENCE_FLOW
from backend.test_helpers.interaction_api import imported_interaction_analysis
from backend.test_helpers.interactions import interaction_record
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.check_models import (
    CheckCommand,
    CheckJournal,
    CheckRecord,
    TimeoutRule,
)
from solution_architect_ai.application.models.inbound.timeout_measurement import (
    HttpObservation,
    RequestMeasurement,
    TimeoutPlan,
)
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Relationship
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.persistence.architecture.codec import decode_model
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
TASK: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}"
RUNS: Final[str] = f"{TASK}/architecture-checks/runs"
QUOTE: Final[str] = "Сервис → Каталог: тайм-аут запроса не более 5 секунд."


def with_catalogue(model: ArchitectureModel) -> ArchitectureModel:
    candidate: str | None = interaction_record()[0].candidate_json
    assert candidate
    seed: ArchitectureModel | None = decode_model(candidate).model
    assert seed
    call: Relationship = next(link for link in seed.relationships if link.kind == "interaction")
    provenance: Provenance = Provenance(
        "manual", "Architect", source_ids=(model.requirements[0].evidence[0].id,)
    )
    return replace(
        model,
        objects=tuple(
            replace(
                obj,
                name={call.source_id: "Сервис", call.target_id: "Каталог"}.get(obj.id, obj.name),
                provenance=provenance,
            )
            for obj in seed.objects
        ),
        relationships=tuple(replace(edge, provenance=provenance) for edge in seed.relationships),
        folders=seed.folders,
        views=seed.views,
        tree_order=seed.tree_order,
    )


async def journal(client: httpx.AsyncClient) -> CheckJournal:
    response: httpx.Response = await client.get(RUNS)
    assert response.status_code == 200, response.text
    return CheckJournal.model_validate_json(response.content)


async def submit(client: httpx.AsyncClient, command: CheckCommand) -> CheckRecord:
    response: httpx.Response = await client.post(RUNS, json=command.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    return CheckRecord.model_validate_json(response.content)


async def prepare_plan(resources: PublicationResources, client: httpx.AsyncClient) -> CheckRecord:
    imported: DraftView = await imported_interaction_analysis(resources, client, quote=QUOTE)
    assert imported.model
    draft: DraftView = await resources.save_model(with_catalogue(imported.model), imported.version)
    assert draft.validation.valid, draft.validation.issues
    requirement: Requirement = imported.model.requirements[0]
    initial: CheckJournal = await journal(client)
    assert initial.draft
    assert initial.draft.version == draft.version
    return await submit(
        client,
        CheckCommand(
            task_id=DEFAULT_TASK_ID,
            draft=initial.draft,
            operation_id=uuid4(),
            declaration=TimeoutRule(
                kind="timeout",
                requirement_id=requirement.id,
                revision=requirement.revision,
                source_id=requirement.evidence[0].id,
                flow_id=REFERENCE_FLOW,
            ),
        ),
    )


def measured_request(record: CheckRecord) -> CheckCommand:
    plan: TimeoutPlan | None = record.timeout_plan
    assert plan
    assert plan.limit_ms == 5000
    assert plan.quote == QUOTE
    sample: RequestMeasurement = RequestMeasurement(
        plan=plan,
        run_id=uuid4(),
        measured_at=datetime.now(UTC),
        clock="monotonic",
        environment="integration",
        method="GET",
        timeout_ms=5000,
        elapsed_us=4_000_000,
        result=HttpObservation(kind="response", status_code=200),
    )
    return record.command.model_copy(
        update={
            "operation_id": sample.run_id,
            "declaration": record.command.declaration.model_copy(update={"measurement": sample}),
        }
    )


async def test_later_brd_preserves_history_but_stales_an_earlier_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        plan: CheckRecord = await prepare_plan(resources, client)
        assert plan.outcome == "not_run"
        sample: CheckCommand = measured_request(plan)
        saved: CheckRecord = await submit(client, sample)
        assert saved.outcome == "passed"
        assert await submit(client, sample) == saved
        before: CheckJournal = await journal(client)
        assert before.current_ids == (sample.operation_id, plan.command.operation_id)
        assert before.history == (saved, plan)

        uploaded: httpx.Response = await client.post(
            f"{TASK}/documents/{plan.source.document_id}/versions",
            params={"operation_id": str(uuid4()), "filename": "interaction-source.txt"},
            content=QUOTE.replace("5 секунд", "3 секунды").encode(),
            headers={"content-type": "text/plain"},
        )
        assert uploaded.status_code == 201, uploaded.text
        after: CheckJournal = await journal(client)
        assert after.draft == before.draft
        assert after.current_ids == ()
        assert after.history == before.history
        assert await submit(client, sample) == saved
        stale: httpx.Response = await client.post(
            RUNS, json=plan.command.model_dump(mode="json") | {"operation_id": str(uuid4())}
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "check_source_changed"
        assert await journal(client) == after
