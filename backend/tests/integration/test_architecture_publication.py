import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import (
    PublicationResources,
    publication_resources,
    save_publication_draft,
)
from backend.test_helpers.publication_events import PublicationBarrier
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(name="resources")
async def publication_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[PublicationResources]:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        yield resources


async def test_publication_freezes_exact_bytes_and_replays_original_result_after_next_commit(
    resources: PublicationResources,
) -> None:
    draft: DraftView = await save_publication_draft(resources, "First selected model", 0)
    assert resources.binding.head_sha is not None
    command: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=draft.version,
        expected_head=resources.binding.head_sha,
        reason="Record the selected architecture",
    )
    first: PublicationResult = await resources.publish(command)
    revision: Revision = await resources.repository.read_revision(resources.scope, first.commit_sha)
    assert revision.parent_shas == (command.expected_head,)
    assert revision.model.name == "First selected model"
    assert revision.model.check_report.method == "not_run"
    assert revision.model_digest == first.model_digest
    session: AsyncSession
    async with resources.sessions() as session:
        operation: ArchitectureOperationRow | None = await session.get(
            ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
        )
        assert operation is not None
        assert operation.stage == "completed"
        assert operation.outcome == "succeeded"
        assert operation.inputs_ready
        assert operation.planned_sha == first.commit_sha
        assert operation.commit_bytes == revision.commit_bytes.encode()
        assert operation.selected_draft_digest != operation.published_model_digest
    current: DraftView = await resources.drafts.get()
    assert current.raw_json == draft.raw_json
    assert current.version == draft.version
    newer: DraftView = await save_publication_draft(resources, "Next selected model", 1)
    assert newer.base_head == first.commit_sha
    second: PublicationResult = await resources.publish(
        PublishDraft(
            operation_id=uuid4(),
            draft_version=2,
            expected_head=first.commit_sha,
            reason="Record next revision",
        )
    )
    assert second.commit_sha != first.commit_sha
    assert await resources.publish(command) == first
    assert (
        await resources.repository.read_head(resources.scope, resources.binding.branch_ref or "")
        == second.commit_sha
    )
    assert (
        await resources.repository.read_revision(resources.scope, first.commit_sha)
    ).model.name == "First selected model"


async def test_same_operation_with_changed_payload_conflicts(
    resources: PublicationResources,
) -> None:
    await save_publication_draft(resources, "Selected", 0)
    assert resources.binding.head_sha is not None
    command: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=1,
        expected_head=resources.binding.head_sha,
        reason="Original reason",
    )
    first: PublicationResult = await resources.publish(command)
    with pytest.raises(ArchitectureFailure) as caught:
        await resources.publish(command.model_copy(update={"reason": "Different reason"}))
    assert caught.value.code == "operation_payload_conflict"
    assert await resources.publish(command) == first


async def test_prepared_is_durable_and_new_draft_survives_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    barrier: PublicationBarrier = PublicationBarrier("after_sql_prepared")
    async with publication_resources(tmp_path, monkeypatch, observer=barrier) as resources:
        selected: DraftView = await save_publication_draft(resources, "Selected version", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Publish selected only",
        )
        pending: asyncio.Task[PublicationResult] = asyncio.create_task(resources.publish(command))
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 5)
            session: AsyncSession
            async with resources.sessions() as session:
                operation: ArchitectureOperationRow | None = await session.scalar(
                    select(ArchitectureOperationRow).where(
                        ArchitectureOperationRow.operation_id == command.operation_id
                    )
                )
                assert operation is not None
                assert operation.stage == "prepared"
                assert not operation.inputs_ready
                assert operation.planned_sha is None
            assert (
                await resources.repository.read_head(
                    resources.scope, resources.binding.branch_ref or ""
                )
                == command.expected_head
            )
            latest: DraftView = await save_publication_draft(
                resources, "Unpublished concurrent edit", 1
            )
            assert latest.version == 2
            assert latest.base_head == selected.base_head
        finally:
            barrier.release.set()
        published: PublicationResult = await pending
        restored: DraftView = await resources.drafts.get()
        assert restored.version == 2
        assert restored.model is not None
        assert restored.model.name == "Unpublished concurrent edit"
        assert (
            await resources.repository.read_revision(resources.scope, published.commit_sha)
        ).model.name == "Selected version"
        with pytest.raises(ArchitectureFailure) as caught:
            await resources.publish(
                PublishDraft(
                    operation_id=uuid4(),
                    draft_version=2,
                    expected_head=published.commit_sha,
                    reason="Requires explicit base acceptance",
                )
            )
        assert caught.value.code == "draft_base_conflict"


async def test_structural_rejection_is_durable_and_keeps_original_draft(
    resources: PublicationResources,
) -> None:
    invalid: ArchitectureModel = ArchitectureModel(resources.scope.workspace_id, "")
    saved: DraftView = await resources.save_model(invalid, 0)
    assert not saved.validation.valid
    assert resources.binding.head_sha is not None
    command: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=1,
        expected_head=resources.binding.head_sha,
        reason="Invalid candidate",
    )
    with pytest.raises(ArchitectureFailure) as caught:
        await resources.publish(command)
    assert caught.value.code == "architecture_model_invalid"
    with pytest.raises(ArchitectureFailure) as replay:
        await resources.publish(command)
    assert replay.value.code == caught.value.code
    current: DraftView = await resources.drafts.get()
    assert current.raw_json == saved.raw_json
    assert current.last_valid_version is None
    assert (
        await resources.repository.read_head(resources.scope, resources.binding.branch_ref or "")
        == command.expected_head
    )
