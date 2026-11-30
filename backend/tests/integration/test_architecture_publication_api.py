from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import (
    publication_resources,
    save_publication_draft,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_http_publication_history_diff_and_original_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        await save_publication_draft(resources, "First HTTP revision", 0)
        url: str = f"/api/tasks/{resources.binding.task_id}/architecture"
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "draft_version": 1,
            "expected_head": resources.binding.head_sha,
            "reason": "Publish HTTP revision",
        }
        first: httpx.Response = await client.post(f"{url}/publications", json=command)
        assert first.status_code == 200, first.text
        first_sha: str = first.json()["commit_sha"]
        assert (await client.get(f"{url}/operations/{command['operation_id']}")).json()[
            "outcome"
        ] == "succeeded"
        await save_publication_draft(resources, "Second HTTP revision", 1)
        second: httpx.Response = await client.post(
            f"{url}/publications",
            json={
                **command,
                "operation_id": str(uuid4()),
                "draft_version": 2,
                "expected_head": first_sha,
            },
        )
        assert second.status_code == 200, second.text
        second_sha: str = second.json()["commit_sha"]
        assert (await client.post(f"{url}/publications", json=command)).json() == first.json()
        old: httpx.Response = await client.get(f"{url}/revisions/{first_sha}")
        assert old.status_code == 200
        assert old.json()["model"]["name"] == "First HTTP revision"
        diff: httpx.Response = await client.get(
            f"{url}/diff", params={"from": first_sha, "to": second_sha}
        )
        assert diff.status_code == 200, diff.text
        assert any(item["path"] == "model.json" for item in diff.json()["files"])
        status: httpx.Response = await client.get(url)
        assert status.json()["binding"]["head_sha"] == second_sha
        assert status.json()["published_draft_version"] == 2
        assert (await client.get(f"{url}/revisions/{'f' * 40}")).status_code == 404
        assert (await client.get(f"{url}/revisions/main")).status_code == 422
        assert (await client.get(f"{url}/operations/{uuid4()}")).status_code == 404
        assert (
            await client.post(
                f"{url}/publications", json={**command, "repository_id": str(uuid4())}
            )
        ).status_code == 422
        assert (
            await client.post(
                f"{url}/publications", json={**command, "reason": "Invalid\u0000reason"}
            )
        ).status_code == 422


async def test_http_task_creation_is_idempotent_and_isolates_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        command: dict[str, str] = {"operation_id": str(uuid4()), "title": "Second task"}
        url: str = f"/api/projects/{resources.binding.project_id}/tasks"
        created: httpx.Response = await client.post(url, json=command)
        assert created.status_code == 201, created.text
        assert created.json()["git_state"] == "ready"
        assert created.json()["base_main_sha"] == resources.binding.base_main_sha
        assert created.json()["task_id"] != str(resources.binding.task_id)
        assert (await client.post(url, json=command)).json() == created.json()
        assert (await client.post(url, json={**command, "title": "Changed"})).status_code == 409
