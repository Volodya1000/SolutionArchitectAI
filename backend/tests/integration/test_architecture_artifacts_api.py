import asyncio
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import publication_resources
from backend.test_helpers.publication_events import PublicationBarrier
from backend.test_helpers.publication_sources import upload_publication_pin
from solution_architect_ai.application.models.architecture_dto import DraftView, ImportDraft
from solution_architect_ai.application.models.architecture_history_models import DraftBaseReview
from solution_architect_ai.application.models.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.task_models import CreateTask, TaskBinding
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_revision_artifacts_share_envelope_and_sources_are_revision_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        pin: SourcePin = await upload_publication_pin(resources)
        await resources.save_model(
            ArchitectureModel(resources.scope.workspace_id, "Pinned snapshot", sources=(pin,)), 0
        )
        assert resources.binding.head_sha is not None
        published: PublicationResult = await resources.publish(
            PublishDraft(
                operation_id=uuid4(),
                draft_version=1,
                expected_head=resources.binding.head_sha,
                reason="Publish pinned snapshot",
            )
        )
        base: str = (
            f"/api/tasks/{resources.binding.task_id}/architecture/revisions/{published.commit_sha}"
        )
        artifacts: list[httpx.Response] = [
            await client.get(f"{base}/artifacts/{kind}") for kind in ("A-01", "A-06", "A-07")
        ]
        assert all(result.status_code == 200 for result in artifacts)
        assert all(
            result.json()["revision"] == artifacts[0].json()["revision"] for result in artifacts
        )
        assert artifacts[0].json()["revision"]["model_digest"] == published.model_digest
        content: httpx.Response = await client.get(f"{base}/sources/{pin.id}/content")
        assert content.status_code == 200
        assert sha256(content.content).hexdigest() == pin.sha256
        parsed: httpx.Response = await client.get(f"{base}/sources/{pin.id}/parsed")
        assert parsed.status_code == 200, parsed.text
        assert str(pin.fragment_id) in parsed.text
        assert (await client.get(f"{base}/sources/{uuid4()}/metadata")).status_code == 404
        created: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"title": "Shared source consumer", "operation_id": str(uuid4())},
        )
        assert created.status_code == 201, created.text
        task_id: UUID = UUID(created.json()["task_id"])
        assert (
            await client.get(f"/api/tasks/{task_id}/architecture/revisions/{published.commit_sha}")
        ).status_code == 404
        second_url: str = f"/api/tasks/{task_id}/architecture-draft"
        saved: httpx.Response = await client.put(
            second_url,
            json={
                "expected_version": 0,
                "model_json": resources.drafts.codec.encode(
                    ArchitectureModel(
                        resources.scope.workspace_id, "References shared source", sources=(pin,)
                    )
                ),
            },
        )
        assert saved.status_code == 200, saved.text
        assert (
            await client.get(f"{second_url}/revisions/1/sources/{pin.id}/content")
        ).content == content.content


async def test_accept_base_appends_reviewed_snapshot_and_replays_without_git_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    barrier: PublicationBarrier = PublicationBarrier("after_sql_prepared")
    async with (
        publication_resources(tmp_path, monkeypatch, observer=barrier) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        component: ArchitectureObject = ArchitectureObject(
            uuid4(), "Published component", ObjectKind.COMPONENT, Provenance("manual", "Architect")
        )
        await resources.save_model(
            ArchitectureModel(resources.scope.workspace_id, "Selected", objects=(component,)), 0
        )
        assert resources.binding.head_sha is not None
        pending: asyncio.Task[PublicationResult] = asyncio.create_task(
            resources.publish(
                PublishDraft(
                    operation_id=uuid4(),
                    draft_version=1,
                    expected_head=resources.binding.head_sha,
                    reason="Publish selected version",
                )
            )
        )
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 5)
            newer: DraftView = await resources.save_model(
                ArchitectureModel(
                    resources.scope.workspace_id, "Concurrent snapshot without component"
                ),
                1,
            )
        finally:
            barrier.release.set()
        published: PublicationResult = await pending
        url: str = f"/api/tasks/{resources.binding.task_id}/architecture-draft"
        reviewed: httpx.Response = await client.get(
            f"{url}/base-review", params={"head": published.commit_sha}
        )
        assert reviewed.status_code == 200, reviewed.text
        review: DraftBaseReview = DraftBaseReview.model_validate_json(reviewed.content)
        assert any(
            item.path == f"objects/{component.id}.json" and item.change == "deleted"
            for item in review.diff.files
        )
        command: dict[str, object] = {
            "operation_id": str(uuid4()),
            "expected_version": 2,
            "old_base": newer.base_head,
            "new_head": published.commit_sha,
            "reviewed_diff_digest": review.reviewed_diff_digest,
        }
        accepted: httpx.Response = await client.post(f"{url}/accept-base", json=command)
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["version"] == 3
        assert accepted.json()["base_head"] == published.commit_sha
        assert (await client.get(f"{url}/revisions/2")).json()["raw_json"] == newer.raw_json
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == published.commit_sha
        )
        assert (await client.post(f"{url}/accept-base", json=command)).json() == accepted.json()
        assert (
            await client.post(
                f"{url}/accept-base", json={**command, "reviewed_diff_digest": "changed"}
            )
        ).status_code == 409
        assert (
            await client.post(f"{url}/accept-base", json={**command, "operation_id": str(uuid4())})
        ).status_code == 409


async def test_legacy_null_base_is_accepted_by_appending_a_new_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        tasks: TaskService = await resources.app.state.dishka_container.get(TaskService)
        prepared: TaskBinding = await tasks.prepare(
            resources.binding.project_id,
            CreateTask(operation_id=uuid4(), title="Legacy draft without a Git base"),
        )
        drafts: ArchitectureService = await resources.factory.for_task(prepared.task_id)
        legacy: DraftView = await drafts.import_draft(
            prepared.task_id,
            ImportDraft(
                expected_version=0,
                model_json=drafts.codec.encode(
                    ArchitectureModel(prepared.workspace_id, "Legacy snapshot")
                ),
            ),
        )
        assert legacy.base_head is None
        publication: ArchitecturePublicationService = await resources.factory.publication_for_task(
            prepared.task_id
        )
        initialized: TaskBinding = await publication.initialize(uuid4())
        assert initialized.head_sha is not None
        url: str = f"/api/tasks/{prepared.task_id}/architecture-draft"
        response: httpx.Response = await client.get(
            f"{url}/base-review", params={"head": initialized.head_sha}
        )
        assert response.status_code == 200, response.text
        review: DraftBaseReview = DraftBaseReview.model_validate_json(response.content)
        accepted: httpx.Response = await client.post(
            f"{url}/accept-base",
            json={
                "operation_id": str(uuid4()),
                "expected_version": 1,
                "old_base": None,
                "new_head": initialized.head_sha,
                "reviewed_diff_digest": review.reviewed_diff_digest,
            },
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["version"] == 2
        assert accepted.json()["base_head"] == initialized.head_sha
        assert (await drafts.get(prepared.task_id, 1)).base_head is None
        assert (await drafts.get(prepared.task_id, 1)).raw_json == legacy.raw_json
