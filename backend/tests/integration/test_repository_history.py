"""Task history is an authorized journal projection, independent of live refs."""

from pathlib import Path
from typing import Final
from uuid import UUID, uuid4, uuid5

import httpx
import pytest

from backend.test_helpers.architecture_resources import (
    publication_resources,
    save_publication_draft,
)
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    RepositoryHistory,
    RevisionFiles,
)
from solution_architect_ai.application.models.inbound.publication_models import PublicationResult

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_history_preserves_reasons_old_files_and_replay_with_unchanged_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        root: str = f"/api/tasks/{resources.binding.task_id}/architecture"
        initial: RepositoryHistory = RepositoryHistory.model_validate_json(
            (await client.get(f"{root}/history")).content
        )
        assert initial.drafts == ()
        assert initial.publications == ()
        main: str | None = initial.observed_main_head
        assert main == resources.binding.head_sha
        await save_publication_draft(resources, "Initial accepted revision", 0)
        accepted: RepositoryHistory = RepositoryHistory.model_validate_json(
            (await client.get(f"{root}/history")).content
        )
        assert accepted.status.observed_head == main
        assert accepted.publications == ()
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "draft_version": 1,
            "expected_head": main,
            "reason": "Фиксируем первоначальное решение архитектора",
        }
        first: httpx.Response = await client.post(f"{root}/publications", json=command)
        assert first.status_code == 200, first.text
        receipt: PublicationResult = PublicationResult.model_validate_json(first.content)
        # Simulate a lost response: repeat exactly the original durable intent.
        replay: httpx.Response = await client.post(f"{root}/publications", json=command)
        assert replay.json() == first.json()
        await save_publication_draft(resources, "Second revision pending publication", 1)
        second: httpx.Response = await client.post(
            f"{root}/publications",
            json={
                **command,
                "operation_id": str(uuid4()),
                "draft_version": 2,
                "expected_head": receipt.commit_sha,
                "reason": "Согласовали новое решение",
            },
        )
        assert second.status_code == 200, second.text
        history: RepositoryHistory = RepositoryHistory.model_validate_json(
            (await client.get(f"{root}/history")).content
        )
        assert history.observed_main_head == main
        assert history.status.observed_head == second.json()["commit_sha"]
        assert [draft.version for draft in history.drafts] == [2, 1]
        assert [entry.reason for entry in history.publications] == [
            "Согласовали новое решение",
            "Фиксируем первоначальное решение архитектора",
        ]
        assert history.publications[1].operation.expected_head == main
        assert history.publications[1].operation.result == receipt
        assert history.publications[1].observed_head == receipt.commit_sha
        assert all(entry.operation.outcome == "succeeded" for entry in history.publications)
        await assert_pinned_files(
            client,
            root,
            receipt,
            main,
            {
                "model.json",
                "view-tree.json",
                f"check-reports/{uuid5(resources.scope.workspace_id, 'architecture-check-report-v1')}.json",
                f"checks/{uuid5(receipt.operation_id, 'structure')}.json",
            },
        )
        # A live ref can diverge without rewriting durable SQL history.
        await resources.repository.commands.run(
            resources.scope.repository_id,
            ("update-ref", resources.binding.branch_ref or "", main or ""),
        )
        diverged: RepositoryHistory = RepositoryHistory.model_validate_json(
            (await client.get(f"{root}/history")).content
        )
        assert diverged.status.observed_head == main
        assert diverged.status.binding.head_sha == second.json()["commit_sha"]
        assert diverged.publications == history.publications
        await assert_task_history_isolated(client, resources.binding.project_id, receipt.commit_sha)


async def assert_task_history_isolated(
    client: httpx.AsyncClient, project_id: UUID, sha: str
) -> None:
    created: httpx.Response = await client.post(
        f"/api/projects/{project_id}/tasks",
        json={"operation_id": str(uuid4()), "title": "Отдельная задача истории"},
    )
    assert created.status_code == 201, created.text
    other: str = created.json()["task_id"]
    isolated: RepositoryHistory = RepositoryHistory.model_validate_json(
        (await client.get(f"/api/tasks/{other}/architecture/history")).content
    )
    assert isolated.publications == ()
    assert isolated.drafts == ()
    assert (
        await client.get(f"/api/tasks/{other}/architecture/revisions/{sha}/files")
    ).status_code == 404


async def assert_pinned_files(
    client: httpx.AsyncClient,
    root: str,
    receipt: PublicationResult,
    main: str | None,
    expected_paths: set[str],
) -> None:
    old: httpx.Response = await client.get(f"{root}/revisions/{receipt.commit_sha}/files")
    assert old.status_code == 200, old.text
    files: RevisionFiles = RevisionFiles.model_validate_json(old.content)
    assert files.revision.commit_sha == receipt.commit_sha
    by_path: dict[str, str] = {file.path: file.content for file in files.files}
    assert set(by_path) == expected_paths
    assert "Initial accepted revision" in by_path["model.json"]
    assert "Second revision" not in by_path["model.json"]
    assert (await client.get(f"{root}/revisions/{main}/files")).status_code == 200
    assert (await client.get(f"{root}/revisions/{'f' * 40}/files")).status_code == 404
    assert (await client.get(f"{root}/revisions/main/files")).status_code == 422
