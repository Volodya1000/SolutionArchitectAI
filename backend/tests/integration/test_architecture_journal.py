import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import (
    publication_resources,
    save_publication_draft,
)
from backend.test_helpers.publication_events import PublicationBarrier
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.architecture.operation_store import operation_value

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE architecture_operations SET commit_bytes=decode('00','hex') WHERE operation_id=:id",
        "UPDATE architecture_operations SET frozen_json='{}' WHERE operation_id=:id",
        "UPDATE architecture_operations SET planned_sha=repeat('0',40) WHERE operation_id=:id",
        "UPDATE architecture_operations SET intent_json='{}' WHERE operation_id=:id",
        "UPDATE architecture_operations SET selected_draft_digest='changed' WHERE operation_id=:id",
    ],
)
async def test_frozen_journal_recipe_cannot_be_rewritten(
    statement: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await save_publication_draft(resources, "Immutable recipe", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Freeze",
        )
        result: PublicationResult = await resources.publish(command)
        session: AsyncSession
        with pytest.raises(IntegrityError) as caught:
            async with resources.sessions() as session, session.begin():
                await session.execute(
                    text(statement),
                    {"id": command.operation_id},
                )
        assert getattr(caught.value.orig, "sqlstate", None) == "23514"
        assert await resources.publish(command) == result


async def test_branch_intent_exclusion_is_durable_before_any_git_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    barrier: PublicationBarrier = PublicationBarrier("after_sql_prepared")
    async with publication_resources(tmp_path, monkeypatch, observer=barrier) as resources:
        await save_publication_draft(resources, "Selected", 0)
        assert resources.binding.head_sha is not None
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(),
            draft_version=1,
            expected_head=resources.binding.head_sha,
            reason="Publish",
        )
        pending: asyncio.Task[PublicationResult] = asyncio.create_task(resources.publish(command))
        try:
            await asyncio.wait_for(barrier.arrived.wait(), 5)
            operation: ArchitectureOperation
            session: AsyncSession
            async with resources.sessions() as session:
                row: ArchitectureOperationRow | None = await session.get(
                    ArchitectureOperationRow, (resources.scope.workspace_id, command.operation_id)
                )
                assert row is not None
                operation = operation_value(row)
                assert not operation.inputs_ready
            store: ArchitecturePublicationStore
            async with resources.service.context.open() as store:
                await store.publication.lock_task(resources.scope.workspace_id)
                with pytest.raises(ArchitectureFailure) as caught:
                    await store.publication.prepare_operation(
                        replace(operation.intent, operation_id=uuid4())
                    )
            assert caught.value.code == "publication_in_progress"
            assert (
                await resources.repository.read_head(
                    resources.scope, resources.binding.branch_ref or ""
                )
                == command.expected_head
            )
        finally:
            barrier.release.set()
        assert (await pending).commit_sha != command.expected_head
