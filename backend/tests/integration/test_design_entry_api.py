import asyncio
from hashlib import sha256
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.persistence.architecture.models import CatalogImportRow
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
ROOT: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"


async def imported_basis(client: httpx.AsyncClient) -> DraftView:
    version: DocumentVersionView
    run: ExtractionView
    version, run = await complete_reporting_analysis(client)
    assert version.version_id in {
        source.version_id for item in run.requirements for source in item.sources
    }
    review: ClarificationView = ClarificationView.model_validate_json(
        (await client.get(f"/api/extractions/{run.id}/clarifications")).content
    )
    response: httpx.Response = await client.post(
        f"{ROOT}/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(run.id),
            "expected_cycle": review.cycle,
            "expected_resume_version": review.resume_version,
        },
    )
    assert response.status_code == 200, response.text
    return DraftView.model_validate_json(response.content)


def catalog_payload(draft: DraftView) -> dict[str, object]:
    assert draft.model is not None
    assert draft.model.analysis is not None
    assert draft.canonical_json
    return {
        "operation_id": str(uuid4()),
        "expected_version": draft.version,
        "expected_digest": sha256(draft.canonical_json.encode()).hexdigest(),
        "expected_analysis_id": str(draft.model.analysis.run_id),
        "expected_cycle": draft.model.analysis.cycle,
        "catalog": {"objects": [{"id": str(UUID(int=201)), "name": "Архив", "kind": "system"}]},
        "view_name": "Архив документов",
        "object_ids": [str(UUID(int=201))],
    }


async def test_catalog_api_saves_first_view_and_replays_original_receipt_after_later_edit(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    basis: DraftView = await imported_basis(analysis_client)
    payload: dict[str, object] = catalog_payload(basis)
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        analysis_client.post(f"{ROOT}/import-catalog", json=payload),
        analysis_client.post(f"{ROOT}/import-catalog", json=payload),
    )
    response: httpx.Response = responses[0]
    assert response.status_code == 200, response.text
    assert responses[1].status_code == 200, responses[1].text
    assert responses[1].json() == response.json()
    catalog: DraftView = DraftView.model_validate_json(response.content)
    assert catalog.version == basis.version + 1
    assert catalog.model is not None
    assert basis.model is not None
    assert catalog.model.analysis == basis.model.analysis
    assert catalog.model.requirements == basis.model.requirements
    assert catalog.model.sources == basis.model.sources
    assert tuple(item.name for item in catalog.model.objects) == ("Архив",)
    assert tuple(item.name for item in catalog.model.views) == ("Архив документов",)
    edited: httpx.Response = await analysis_client.post(
        f"{ROOT}/commands",
        json={
            "expected_version": catalog.version,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(UUID(int=201)),
                    "name": "Архив после правки",
                }
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    replay: httpx.Response = await analysis_client.post(f"{ROOT}/import-catalog", json=payload)
    assert replay.status_code == 200
    assert replay.json() == response.json()
    assert (await analysis_client.get(ROOT)).json()["version"] == catalog.version + 1
    payload["view_name"] = "Иное содержимое той же команды"
    conflict: httpx.Response = await analysis_client.post(f"{ROOT}/import-catalog", json=payload)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "operation_conflict"
    session: AsyncSession
    async with analysis_sessions() as session:
        assert await session.scalar(select(func.count()).select_from(CatalogImportRow)) == 1


@pytest.mark.parametrize("defect", ["digest", "cycle", "missing_owner", "unknown_view"])
async def test_invalid_catalog_or_stale_basis_does_not_create_revision(
    analysis_client: httpx.AsyncClient, defect: str
) -> None:
    basis: DraftView = await imported_basis(analysis_client)
    payload: dict[str, object] = catalog_payload(basis)
    if defect == "digest":
        payload["expected_digest"] = "0" * 64
    elif defect == "cycle":
        payload["expected_cycle"] = 99
    elif defect == "missing_owner":
        payload["catalog"] = {
            "objects": [
                {
                    "id": str(UUID(int=201)),
                    "name": "Ошибка владельца",
                    "kind": "component",
                    "owner_id": str(uuid4()),
                }
            ]
        }
    else:
        payload["object_ids"] = [str(uuid4())]
    response: httpx.Response = await analysis_client.post(f"{ROOT}/import-catalog", json=payload)
    assert response.status_code == 409, response.text
    expected_code: str = {
        "digest": "draft_version_conflict",
        "cycle": "analysis_version_conflict",
        "missing_owner": "catalog_invalid",
        "unknown_view": "catalog_invalid",
    }[defect]
    assert response.json()["code"] == expected_code
    assert (await analysis_client.get(ROOT)).json() == basis.model_dump(mode="json")
