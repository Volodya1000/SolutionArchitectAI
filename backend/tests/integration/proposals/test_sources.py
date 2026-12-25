import asyncio
from collections.abc import AsyncGenerator
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.proposal_http import ProposalHttpCase
from backend.test_helpers.proposals import (
    WORKSPACE,
    proposal_record,
    proposal_stores,
    ready_record,
)
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalSource,
    ProposalStatus,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.persistence.documents.document_models import ParsedDocumentRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def source_chunks() -> AsyncGenerator[bytes]:
    yield b"Protected historical source: sales ingestion is isolated."


async def saved_source(
    case: ProposalHttpCase,
) -> tuple[DocumentVersionView, SourcePin]:
    documents: DocumentService = await case.resources.app.state.dishka_container.get(
        DocumentService
    )
    version: DocumentVersionView = await documents.upload(
        UploadDocument(
            operation_id=uuid4(), filename="historical-source.txt", mime_type="text/plain"
        ),
        source_chunks(),
    )
    parsed: ParsedDocument = await documents.get_parsed_document(version.version_id)
    quote: str = "Protected historical source: sales ingestion is isolated."
    return version, SourcePin(
        evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            parsed.fragments[0].fragment_id,
            parsed.fragments[0].locator,
            quote,
        ),
        version.file_id,
        version.version_id,
        version.sha256,
        media_type=version.mime_type,
        original_name=version.original_name,
        size_bytes=version.size,
        parser_version=parsed.parser_version,
        parse_digest=parse_digest(parsed),
        fragment_id=parsed.fragments[0].fragment_id,
        locator=parsed.fragments[0].locator,
        quote=quote,
        evidence_status=EvidenceStatus.VERIFIED,
    )


@pytest.mark.parametrize("corruption", ["bytes", "parse", "unavailable"])
async def test_read_revalidates_real_historical_source_without_disclosing_paths_or_quote(
    proposal_api: ProposalHttpCase, corruption: str
) -> None:
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await saved_source(proposal_api)
    record: ProposalRecord = proposal_record(
        proposal_api.chat_id, base=ArchitectureModel(WORKSPACE, "Protected base", sources=(pin,))
    )
    record = replace(
        record,
        state=ProposalState.from_view(
            record.view.model_copy(
                update={
                    "requirement": record.view.requirement.model_copy(
                        update={
                            "sources": (
                                ProposalSource(
                                    id=pin.id, quote=pin.quote or "", locator=str(pin.locator)
                                ),
                            )
                        }
                    ),
                }
            )
        ),
    )
    await proposal_api.save(record)
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        await store.fail(record.view.proposal_id, ProposalStatus.FAILED, "Generation stopped")
    url: str = f"{proposal_api.root}/proposals/{record.view.proposal_id}"
    first: httpx.Response = await proposal_api.client.get(url)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "failed"
    assert first.json()["requirement"]["sources"] == [
        {"id": str(pin.id), "quote": pin.quote, "locator": str(pin.locator), "view_url": None}
    ]
    original: Path = proposal_api.source_root / version.storage_key
    if corruption == "bytes":
        await asyncio.to_thread(original.write_bytes, b"Altered source content")
    elif corruption == "unavailable":
        await asyncio.to_thread(original.unlink)
    else:
        session: AsyncSession
        async with proposal_api.resources.sessions() as session, session.begin():
            await session.execute(
                update(ParsedDocumentRow)
                .where(ParsedDocumentRow.version_id == version.version_id)
                .values(digest="0" * 64)
            )

    response: httpx.Response = await proposal_api.client.get(url)

    assert response.status_code == 409, response.text
    assert response.json() == {
        "code": "source_pin_unverifiable",
        "message": "Required source evidence is unavailable or unverifiable",
    }
    assert version.storage_key not in response.text
    assert str(proposal_api.source_root) not in response.text
    assert "Protected historical source" not in response.text


@pytest.mark.parametrize("action", ["reject", "cancel"])
@pytest.mark.parametrize("source_failure", ["missing", "corrupt", "denied"])
async def test_command_and_replay_do_not_disclose_a_protected_source(
    proposal_api: ProposalHttpCase,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    source_failure: str,
) -> None:
    version: DocumentVersionView
    pin: SourcePin
    version, pin = await saved_source(proposal_api)
    record: ProposalRecord = proposal_record(
        proposal_api.chat_id, base=ArchitectureModel(WORKSPACE, "Protected base", sources=(pin,))
    )
    record = replace(
        record,
        state=ProposalState.from_view(
            record.view.model_copy(
                update={
                    "requirement": record.view.requirement.model_copy(
                        update={
                            "sources": (
                                ProposalSource(
                                    id=pin.id, quote=pin.quote or "", locator=str(pin.locator)
                                ),
                            )
                        }
                    )
                }
            )
        ),
    )
    if action == "reject":
        record = ready_record(record)
    await proposal_api.save(record)
    url: str = f"{proposal_api.root}/proposals/{record.view.proposal_id}"
    await make_source_unavailable(
        proposal_api.source_root / version.storage_key, source_failure, monkeypatch
    )
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=record.view.base_version,
        expected_review_digest=record.view.review_digest,
        reason="Decision after prior review" if action == "reject" else None,
    )
    first: httpx.Response = await proposal_api.client.post(
        f"{url}/{action}", json=command.model_dump(mode="json")
    )
    replay: httpx.Response = await proposal_api.client.post(
        f"{url}/{action}", json=command.model_dump(mode="json")
    )
    card: httpx.Response = await proposal_api.client.get(url)

    assert first.status_code == replay.status_code == 200, (first.text, replay.text)
    assert first.json() == replay.json()
    assert first.json()["status"] == ("rejected" if action == "reject" else "cancelled")
    assert pin.quote
    assert all(pin.quote not in response.text for response in (first, replay, card))
    assert card.status_code in (403, 409), card.text
    progress: httpx.Response = await proposal_api.client.get(f"{url}/status")
    assert progress.status_code == 200, progress.text
    assert progress.json() == {
        "proposal_id": str(record.view.proposal_id),
        "chat_id": str(proposal_api.chat_id),
        "status": "rejected" if action == "reject" else "cancelled",
        "base_version": record.view.base_version,
        "actions": [],
    }


async def make_source_unavailable(
    original: Path, source_failure: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if source_failure == "missing":
        await asyncio.to_thread(original.unlink)
    elif source_failure == "corrupt":
        await asyncio.to_thread(original.write_bytes, b"Altered source content")
    else:

        async def deny(*_args: object, **_kwargs: object) -> None:
            raise PermissionDenied("source_access_denied")

        monkeypatch.setattr(SourcePinService, "verify_source_pins", deny)
