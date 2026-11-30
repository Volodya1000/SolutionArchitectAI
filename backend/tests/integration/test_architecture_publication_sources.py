import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import publication_resources
from backend.test_helpers.publication_sources import upload_publication_pin
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.publication_models import (
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Source
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.persistence.architecture.models import (
    SourcePublicationPinRow,
    SourceReservationRow,
)

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_metadata_only_legacy_source_cannot_bypass_publication_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        await resources.save_model(
            ArchitectureModel(
                resources.scope.workspace_id,
                "Legacy metadata",
                sources=(
                    Source(
                        uuid4(), "document alias", "version alias", "a" * 64, "source.md", "section"
                    ),
                ),
            ),
            0,
        )
        assert resources.binding.head_sha is not None
        with pytest.raises(ArchitectureFailure) as caught:
            await resources.publish(
                PublishDraft(
                    operation_id=uuid4(),
                    draft_version=1,
                    expected_head=resources.binding.head_sha,
                    reason="Metadata cannot establish source evidence",
                )
            )
        assert caught.value.code == "source_pin_unverifiable"


async def test_publication_rechecks_original_bytes_and_keeps_durable_rejection_after_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        pin: SourcePin = await upload_publication_pin(resources)
        await resources.save_model(
            ArchitectureModel(resources.scope.workspace_id, "Verified original", sources=(pin,)), 0
        )
        assert resources.binding.head_sha is not None
        first: PublicationResult = await resources.publish(
            PublishDraft(
                operation_id=uuid4(),
                draft_version=1,
                expected_head=resources.binding.head_sha,
                reason="First verification",
            )
        )
        revision: Revision = await resources.repository.read_revision(
            resources.scope, first.commit_sha
        )
        await resources.save_model(
            replace(revision.model, name="Previously passed evidence must be checked again"), 1
        )
        documents: DocumentService = await resources.app.state.dishka_container.get(DocumentService)
        version: DocumentVersionView = await documents.get_version_in_workspace(
            pin.version_id, resources.scope.workspace_id
        )
        original: bytes = await documents.read_in_workspace(
            pin.version_id, resources.scope.workspace_id
        )
        path: Path = bootstrap().storage.root / version.storage_key
        await asyncio.to_thread(path.write_bytes, b"Tampered original bytes")
        command: PublishDraft = PublishDraft(
            operation_id=uuid4(), draft_version=2, expected_head=first.commit_sha, reason="Recheck"
        )
        try:
            with pytest.raises(ArchitectureFailure) as caught:
                await resources.publish(command)
            assert caught.value.code == "source_pin_unverifiable"
        finally:
            await asyncio.to_thread(path.write_bytes, original)
        with pytest.raises(ArchitectureFailure) as replay:
            await resources.publish(command)
        assert replay.value.code == "source_pin_unverifiable"
        assert (
            await resources.repository.read_head(
                resources.scope, resources.binding.branch_ref or ""
            )
            == first.commit_sha
        )
        session: AsyncSession
        async with resources.sessions() as session:
            assert not (
                list(
                    await session.scalars(
                        select(SourceReservationRow).where(
                            SourceReservationRow.operation_id == command.operation_id
                        )
                    )
                )
            )
            assert (
                await session.get(
                    SourcePublicationPinRow,
                    (resources.scope.repository_id, first.commit_sha, pin.version_id),
                )
                is not None
            )
        assert (
            await resources.publish(command.model_copy(update={"operation_id": uuid4()}))
        ).commit_sha != first.commit_sha
