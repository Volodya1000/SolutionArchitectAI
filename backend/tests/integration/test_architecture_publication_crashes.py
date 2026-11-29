from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import (
    PublicationResources,
    publication_resources,
)
from backend.test_helpers.publication_faults import restart_publication, run_crashing_backend
from backend.test_helpers.publication_sources import upload_publication_pin
from solution_architect_ai.application.models.architecture_dto import DraftView
from solution_architect_ai.application.models.git_models import Revision
from solution_architect_ai.application.models.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.infrastructure.git.git_commands import GitCommands
from solution_architect_ai.persistence.architecture.models import (
    SourcePublicationPinRow,
    SourceReservationRow,
)
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
FAILPOINTS: Final[tuple[str, ...]] = (
    "after_sql_prepared",
    "after_recipe_freeze",
    "after_commit_write",
    "after_staging_ref",
    "after_ref_cas",
    "before_result_sql_commit",
    "before_http_response",
)


@pytest.mark.parametrize("point", FAILPOINTS)
async def test_backend_kill_restart_recovers_exactly_one_commit(
    point: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        pin: SourcePin = await upload_publication_pin(resources)
        selected: DraftView = await resources.save_model(
            ArchitectureModel(
                resources.scope.workspace_id, "Selected before process kill", sources=(pin,)
            ),
            0,
        )
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Keep frozen crash recovery identity",
        )
        await run_crashing_backend(resources, command, point, tmp_path)
        frozen_sha: str | None
        session: AsyncSession
        async with resources.sessions() as session:
            row: ArchitectureOperationRow | None = await session.get(
                ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
            )
            assert row is not None
            frozen_sha = row.planned_sha
            if point != "after_sql_prepared":
                assert frozen_sha is not None
        published: PublicationResult = await restart_publication(resources, command)
        assert frozen_sha is None or published.commit_sha == frozen_sha
        await assert_git_evidence(resources, command, published, selected.raw_json)


async def assert_git_evidence(
    resources: PublicationResources,
    command: PublishDraft,
    published: PublicationResult,
    raw_json: str,
) -> None:
    revision: Revision = await resources.repository.read_revision(
        resources.scope, published.commit_sha
    )
    assert revision.parent_shas == (command.expected_head,)
    assert revision.model.name == "Selected before process kill"
    assert f"Operation-Id: {command.operation_id}" in revision.commit_bytes
    assert (await resources.drafts.get(resources.binding.task_id)).raw_json == raw_json
    commands: GitCommands = resources.repository.commands
    count: bytes = (
        await commands.run(
            resources.scope.repository_id,
            ("rev-list", "--count", f"{command.expected_head}..{resources.binding.branch_ref}"),
        )
    ).stdout
    assert count.strip() == b"1"
    assert (
        await commands.ref(resources.scope.repository_id, "refs/heads/main")
        == command.expected_head
    )
    assert (
        await commands.ref(resources.scope.repository_id, f"refs/revisions/{published.commit_sha}")
        == published.commit_sha
    )
    assert (
        await commands.ref(resources.scope.repository_id, f"refs/operations/{command.operation_id}")
        is None
    )
    await commands.run(resources.scope.repository_id, ("fsck", "--full"))
    async with resources.sessions() as session:
        completed: ArchitectureOperationRow | None = await session.scalar(
            select(ArchitectureOperationRow).where(
                ArchitectureOperationRow.operation_id == command.operation_id
            )
        )
        assert completed is not None
        assert completed.stage == "completed"
        assert completed.commit_bytes == revision.commit_bytes.encode()
        assert not (
            list(
                await session.scalars(
                    select(SourceReservationRow).where(
                        SourceReservationRow.operation_id == command.operation_id
                    )
                )
            )
        )
        source: SourcePin = next(
            pin for pin in revision.model.sources if isinstance(pin, SourcePin)
        )
        assert (
            await session.get(
                SourcePublicationPinRow,
                (resources.scope.repository_id, published.commit_sha, source.version_id),
            )
            is not None
        )
