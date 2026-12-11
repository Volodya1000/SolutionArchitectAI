"""Selected immutable drafts use the real journal, PostgreSQL locks and Git CAS."""

import asyncio
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import (
    PublicationResources,
    publication_resources,
    save_publication_draft,
)
from backend.test_helpers.publication_faults import restart_publication, run_crashing_backend
from backend.test_helpers.publication_sources import upload_publication_pin
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView, ImportDraft
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    AcceptDraftBase,
    DraftBaseReview,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    PublicationResult,
    PublishDraft,
    SelectedDraftPublication,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def selected_command(resources: PublicationResources, version: int) -> PublishDraft:
    assert resources.binding.head_sha is not None
    review: DraftPublicationReview = await resources.service.review(
        resources.binding.task_id, version, resources.binding.head_sha
    )

    return PublishDraft(
        operation_id=uuid4(),
        draft_version=version,
        expected_head=review.expected_head,
        reason="Publish the explicitly reviewed immutable draft",
        selection=SelectedDraftPublication(
            expected_current_version=review.current_draft_version,
            selected_draft_digest=review.draft_digest,
            reviewed_diff_digest=review.reviewed_diff_digest,
        ),
    )


async def assert_selected_journal(
    resources: PublicationResources,
    command: PublishDraft,
    result: PublicationResult,
    review: DraftPublicationReview,
) -> None:
    async with resources.sessions() as session:
        row: ArchitectureOperationRow | None = await session.get(
            ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
        )
        assert row is not None
        assert row.draft_version == command.draft_version
        assert row.selected_draft_digest == review.draft_digest
        assert row.planned_sha == result.commit_sha


async def review_and_accept_base(
    client: httpx.AsyncClient, base_url: str, second: DraftView, h0a: PublicationResult
) -> tuple[AcceptDraftBase, DraftView]:
    response: httpx.Response = await client.get(
        f"{base_url}/base-review", params={"head": h0a.commit_sha}
    )
    assert response.status_code == 200, response.text
    base: DraftBaseReview = DraftBaseReview.model_validate_json(response.content)
    assert base.draft_version == second.version
    assert base.old_base == second.base_head
    assert any(
        file.path == "model.json"
        and file.before is not None
        and "Accepted Ч1" in file.before
        and file.after is not None
        and "Correction Ч2" in file.after
        for file in base.diff.files
    )
    acceptance: AcceptDraftBase = AcceptDraftBase(
        operation_id=uuid4(),
        expected_version=second.version,
        old_base=base.old_base,
        new_head=base.new_head,
        reviewed_diff_digest=base.reviewed_diff_digest,
    )
    accepted: httpx.Response = await client.post(
        f"{base_url}/accept-base", json=acceptance.model_dump(mode="json")
    )
    assert accepted.status_code == 200, accepted.text
    return acceptance, DraftView.model_validate_json(accepted.content)


async def publish_reviewed_historical_snapshot(
    client: httpx.AsyncClient, resources: PublicationResources, second: DraftView, pin: SourcePin
) -> tuple[PublishDraft, PublicationResult]:
    root: str = f"/api/tasks/{resources.binding.task_id}/architecture"
    command: PublishDraft = await selected_command(resources, 1)
    review_response: httpx.Response = await client.get(
        f"{root}/publication-review",
        params={"draft_version": 1, "head": command.expected_head},
    )
    assert review_response.status_code == 200, review_response.text
    review: DraftPublicationReview = DraftPublicationReview.model_validate_json(
        review_response.content
    )
    assert review.draft_version == 1
    assert review.current_draft_version == 2
    assert review.requires_base_review
    assert review.diff.from_sha == command.expected_head
    assert any(
        file.path == "model.json" and file.after is not None and "Accepted Ч1" in file.after
        for file in review.diff.files
    )
    legacy: dict[str, object] = command.model_dump(mode="json", exclude={"selection"})
    rejected: httpx.Response = await client.post(f"{root}/publications", json=legacy)
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "draft_version_conflict"
    published: httpx.Response = await client.post(
        f"{root}/publications", json=command.model_dump(mode="json")
    )
    assert published.status_code == 200, published.text
    h0a: PublicationResult = PublicationResult.model_validate_json(published.content)
    assert h0a.draft_version == 1
    revision: Revision = await resources.repository.read_revision(resources.scope, h0a.commit_sha)
    assert revision.parent_shas == (command.expected_head,)
    assert revision.model.name == "Accepted Ч1"
    assert revision.model.sources == (pin,)
    assert await resources.drafts.get() == second
    await assert_selected_journal(resources, command, h0a, review)
    blocked: httpx.Response = await client.post(
        f"{root}/publications",
        json={
            **legacy,
            "operation_id": str(uuid4()),
            "draft_version": second.version,
            "expected_head": h0a.commit_sha,
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "draft_base_conflict"
    return command, h0a


async def test_historical_h0a_preserves_newer_draft_then_explicit_base_review_publishes_correction(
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
            ArchitectureModel(resources.scope.workspace_id, "Accepted Ч1", sources=(pin,)), 0
        )
        second: DraftView = await resources.save_model(
            ArchitectureModel(resources.scope.workspace_id, "Correction Ч2", sources=(pin,)), 1
        )
        command: PublishDraft
        h0a: PublicationResult
        command, h0a = await publish_reviewed_historical_snapshot(client, resources, second, pin)
        base_url: str = f"/api/tasks/{resources.binding.task_id}/architecture-draft"
        acceptance: AcceptDraftBase
        rebased: DraftView
        acceptance, rebased = await review_and_accept_base(client, base_url, second, h0a)
        assert rebased.version == second.version + 1
        assert rebased.base_head == h0a.commit_sha
        correction: PublicationResult = await resources.publish(
            PublishDraft(
                operation_id=uuid4(),
                draft_version=rebased.version,
                expected_head=h0a.commit_sha,
                reason="Publish correction after explicit base acceptance",
            )
        )
        fixed: Revision = await resources.repository.read_revision(
            resources.scope, correction.commit_sha
        )
        assert fixed.parent_shas == (h0a.commit_sha,)
        assert fixed.model.name == "Correction Ч2"
        assert correction.commit_sha != h0a.commit_sha
        assert await resources.drafts.get(second.version) == second
        assert (
            await client.post(
                f"/api/tasks/{resources.binding.task_id}/architecture/publications",
                json=command.model_dump(mode="json"),
            )
        ).json() == h0a.model_dump(mode="json")
        assert (
            DraftView.model_validate_json(
                (
                    await client.post(
                        f"{base_url}/accept-base", json=acceptance.model_dump(mode="json")
                    )
                ).content
            )
            == rebased
        )
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == correction.commit_sha
        )
        assert (
            await resources.repository.read_head(resources.scope, "refs/heads/main")
            == command.expected_head
        )


async def test_two_selected_publications_cannot_substitute_each_others_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "First competing snapshot", 0)
        await save_publication_draft(resources, "Second competing snapshot", 1)
        current: DraftView = await save_publication_draft(resources, "Keep current Ч3", 2)
        first: PublishDraft = await selected_command(resources, 1)
        second: PublishDraft = await selected_command(resources, 2)
        results: list[PublicationResult | BaseException] = list(
            await asyncio.gather(
                resources.publish(first),
                resources.publish(second),
                return_exceptions=True,
            )
        )
        successes: list[PublicationResult] = [
            row for row in results if isinstance(row, PublicationResult)
        ]
        failures: list[ArchitectureFailure] = [
            row for row in results if isinstance(row, ArchitectureFailure)
        ]
        assert len(successes) == len(failures) == 1
        assert failures[0].code == "git_head_conflict"
        winner: PublicationResult = successes[0]
        names: dict[int, str] = {1: "First competing snapshot", 2: "Second competing snapshot"}
        revision: Revision = await resources.repository.read_revision(
            resources.scope, winner.commit_sha
        )
        assert revision.model.name == names[winner.draft_version]
        assert revision.parent_shas == (first.expected_head,)
        assert await resources.drafts.get() == current


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("current", "draft_version_conflict"),
        ("digest", "draft_digest_mismatch"),
        ("review", "publication_review_conflict"),
    ],
)
async def test_selected_publication_rejects_a_changed_review_without_writing_git(
    change: str, code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Selected immutable Ч1", 0)
        await save_publication_draft(resources, "Current Ч2", 1)
        command: PublishDraft = await selected_command(resources, 1)
        assert command.selection is not None
        if change == "current":
            await save_publication_draft(resources, "Current advanced to Ч3", 2)
        else:
            field: str = "selected_draft_digest" if change == "digest" else "reviewed_diff_digest"
            command = PublishDraft.model_validate(
                command.model_dump()
                | {"selection": command.selection.model_dump() | {field: "0" * 64}}
            )
        with pytest.raises(ArchitectureFailure) as caught:
            await resources.publish(command)
        assert caught.value.code == code
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == command.expected_head
        )


@pytest.mark.parametrize("point", ["after_sql_prepared", "after_ref_cas"])
async def test_selected_snapshot_recovers_after_process_loss_with_newer_draft_present(
    point: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Chosen historical Ч1", 0)
        current: DraftView = await save_publication_draft(resources, "Preserved Ч2", 1)
        command: PublishDraft = await selected_command(resources, 1)
        await run_crashing_backend(resources, command, point, tmp_path)
        result: PublicationResult = await restart_publication(resources, command)
        revision: Revision = await resources.repository.read_revision(
            resources.scope, result.commit_sha
        )
        assert result.draft_version == 1
        assert revision.model.name == "Chosen historical Ч1"
        assert revision.parent_shas == (command.expected_head,)
        assert await resources.drafts.get() == current


async def test_foreign_or_missing_draft_version_never_resolves_outside_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        local: DraftView = await save_publication_draft(resources, "Local version one", 0)
        command: PublishDraft = await selected_command(resources, 1)
        created: httpx.Response = await client.post(
            f"/api/projects/{resources.binding.project_id}/tasks",
            json={"operation_id": str(uuid4()), "title": "Foreign snapshot task"},
        )
        assert created.status_code == 201, created.text

        foreign: ArchitectureService = await resources.factory.for_task(
            UUID(created.json()["task_id"]), write=True
        )
        await foreign.import_draft(
            ImportDraft(
                expected_version=0,
                model_json=foreign.codec.encode(
                    ArchitectureModel(resources.scope.workspace_id, "Foreign version one")
                ),
            )
        )
        await foreign.import_draft(
            ImportDraft(
                expected_version=1,
                model_json=foreign.codec.encode(
                    ArchitectureModel(resources.scope.workspace_id, "Foreign version two")
                ),
            )
        )
        root: str = f"/api/tasks/{resources.binding.task_id}/architecture"
        assert (
            await client.get(
                f"{root}/publication-review",
                params={"draft_version": 2, "head": command.expected_head},
            )
        ).status_code == 404
        body: dict[str, object] = command.model_dump(mode="json") | {"draft_version": 2}
        assert (await client.post(f"{root}/publications", json=body)).status_code == 404
        assert await resources.drafts.get() == local
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == command.expected_head
        )
