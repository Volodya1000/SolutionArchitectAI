import asyncio
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx

from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.domain.runs import RunStatus

BRD: Final[Path] = Path(__file__).parents[2] / "docs/examples/reporting-system.md"


async def complete_reporting_analysis(
    client: httpx.AsyncClient,
    expected_status: RunStatus = RunStatus.COMPLETED,
    *,
    root: str = "/api",
) -> tuple[DocumentVersionView, ExtractionView]:
    content: bytes = BRD.read_bytes()
    assert len(content) == 18047
    assert (
        sha256(content).hexdigest()
        == "a9820f2ff6a9c67e6c9c739f05d46006c7e64a6848befcca254a152c9f280309"
    )
    uploaded: httpx.Response = await client.post(
        f"{root}/documents",
        params={"operation_id": str(uuid4()), "filename": "reporting-system.md"},
        content=content,
        headers={"content-type": "text/markdown"},
    )
    assert uploaded.status_code == 201, uploaded.text
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    started: httpx.Response = await client.post(
        f"{root}/extractions",
        json={"operation_id": str(uuid4()), "version_ids": [str(version.version_id)]},
    )
    assert started.status_code == 202, started.text
    run_id: UUID = ExtractionView.model_validate_json(started.content).id
    async with asyncio.timeout(120):
        while True:
            response: httpx.Response = await client.get(f"{root}/extractions/{run_id}")
            assert response.status_code == 200, response.text
            view: ExtractionView = ExtractionView.model_validate_json(response.content)
            if view.status.terminal or view.status == expected_status:
                assert view.status == expected_status, view.model_dump_json()
                return version, view
            await asyncio.sleep(0.05)
