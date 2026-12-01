import asyncio
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposals import WORKSPACE, proposal_record, proposal_stores, ready_record
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalSource,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
from solution_architect_ai.persistence.documents.document_models import ParsedDocumentRow
from solution_architect_ai.persistence.models import ChatRow, MessageRow
from solution_architect_ai.persistence.proposals import ProposalCommandRow, SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass
class ProposalHttpCase:
    resources: PublicationResources
    client: httpx.AsyncClient
    chat_id: UUID
    source_root: Path

    @property
    def root(self) -> str:
        return f"/api/tasks/{self.resources.binding.task_id}"

    async def save(self, record: ProposalRecord) -> None:
        store: SqlAlchemyProposalStore
        async with proposal_stores(self.resources.sessions).open() as store:
            await store.claim(
                replace(record, view=record.view.model_copy(update={"status": "running"})), "1" * 64
            )
            if record.view.status != "running":
                assert await store.finish(record)

    async def reject(self, record: ProposalRecord, command: ProposalCommand) -> httpx.Response:
        return await self.client.post(
            f"{self.root}/proposals/{record.view.proposal_id}/reject",
            json=command.model_dump(mode="json"),
        )


@pytest.fixture(name="proposal_api")
async def proposal_api_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[ProposalHttpCase]:
    async with (
        publication_resources(tmp_path, monkeypatch) as resources,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client,
    ):
        response: httpx.Response = await client.post("/api/chats", json={"title": "Proposal API"})
        assert response.status_code == 201, response.text
        yield ProposalHttpCase(resources, client, UUID(response.json()["id"]), tmp_path / "files")


async def test_index_links_exact_card_message_and_ignores_ordinary_text(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    await proposal_api.save(record)
    ordinary_id: UUID = uuid4()
    other_chat: UUID = uuid4()
    session: AsyncSession
    async with proposal_api.resources.sessions() as session, session.begin():
        session.add(
            MessageRow(
                id=ordinary_id,
                chat_id=proposal_api.chat_id,
                role="assistant",
                content="Предложение изменения архитектуры",
                position=2,
                incomplete=False,
            )
        )
        session.add(ChatRow(id=other_chat, task_id=record.view.task_id, title="Other indexed chat"))
    await proposal_api.save(proposal_record(other_chat))

    response: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals"
    )

    assert response.status_code == 200, response.text
    assert response.json() == [str(record.view.message_id)]
    snapshot: httpx.Response = await proposal_api.client.get(f"/api/chats/{proposal_api.chat_id}")
    assert snapshot.status_code == 200, snapshot.text
    assert [item["id"] for item in snapshot.json()["messages"]] == [
        str(record.view.message_id),
        str(ordinary_id),
    ]
    card: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{record.view.message_id}"
    )
    assert card.status_code == 200, card.text
    assert card.json()["message_id"] == str(record.view.message_id)
    assert card.json()["chat_id"] == str(proposal_api.chat_id)
    assert (
        card.json()["request_text"] == "Assign daily sales ingestion and compare a separate worker."
    )


async def test_reject_replays_exact_receipt_without_draft_or_git_change(
    proposal_api: ProposalHttpCase,
) -> None:
    ready: ProposalRecord = ready_record(proposal_record(proposal_api.chat_id))
    await proposal_api.save(ready)
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=7,
        expected_review_digest="f" * 64,
        reason="Keep ingestion separate from customer queries.",
    )
    head: str = await proposal_api.resources.repository.read_head(
        proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
    )

    first: httpx.Response = await proposal_api.reject(ready, command)
    replay: httpx.Response = await proposal_api.reject(ready, command)

    assert first.status_code == replay.status_code == 200, (first.text, replay.text)
    assert first.json() == replay.json()
    assert first.json()["status"] == "rejected"
    assert first.json()["reason"] == "Keep ingestion separate from customer queries."
    assert first.json()["decision_actor_id"] == str(proposal_api.resources.factory.actor.id)
    assert first.json()["decision_actor_name"] == proposal_api.resources.factory.actor.name
    assert first.json()["decided_at"] is not None
    assert first.json()["actions"] == []
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(ready.view.proposal_id)
        assert saved == replace(
            ready,
            view=ready.view.model_copy(
                update={
                    "status": "rejected",
                    "reason": command.reason,
                    "decision_actor_id": proposal_api.resources.factory.actor.id,
                    "decision_actor_name": proposal_api.resources.factory.actor.name,
                    "decided_at": saved.view.decided_at,
                }
            ),
        )
    session: AsyncSession
    async with proposal_api.resources.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ArchitectureRevisionRow)) == 0
        assert await session.scalar(select(func.count()).select_from(ProposalCommandRow)) == 2
        assert await session.scalar(select(func.count()).select_from(MessageRow)) == 1
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == head
    )


async def test_concurrent_decisions_share_workspace_operation_namespace(
    proposal_api: ProposalHttpCase,
) -> None:
    records: tuple[ProposalRecord, ProposalRecord] = (
        ready_record(proposal_record(proposal_api.chat_id)),
        ready_record(proposal_record(proposal_api.chat_id)),
    )
    for record in records:
        await proposal_api.save(record)
    operation_id: UUID = uuid4()
    commands: tuple[ProposalCommand, ProposalCommand] = (
        ProposalCommand(
            operation_id=operation_id,
            expected_version=7,
            expected_review_digest="f" * 64,
            reason="First reason",
        ),
        ProposalCommand(
            operation_id=operation_id,
            expected_version=7,
            expected_review_digest="f" * 64,
            reason="Different reason",
        ),
    )

    responses: Sequence[httpx.Response] = await asyncio.gather(
        proposal_api.reject(records[0], commands[0]), proposal_api.reject(records[1], commands[1])
    )

    assert sorted(response.status_code for response in responses) == [200, 409]
    assert (
        next(response.json()["code"] for response in responses if response.status_code == 409)
        == "proposal_operation_conflict"
    )
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: list[ProposalRecord] = [
            await store.get(record.view.proposal_id) for record in records
        ]
    assert sorted(record.view.status for record in saved) == ["ready", "rejected"]


async def test_reject_and_revise_race_commits_one_terminal_outcome(
    proposal_api: ProposalHttpCase,
) -> None:
    parent: ProposalRecord = ready_record(proposal_record(proposal_api.chat_id))
    await proposal_api.save(parent)
    child: ProposalRecord = proposal_record(
        proposal_api.chat_id,
        command=parent.command.model_copy(
            update={
                "operation_id": uuid4(),
                "parent_proposal_id": parent.view.proposal_id,
                "feedback": "Compare independent worker maintenance.",
            }
        ),
    )
    reject: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=7,
        expected_review_digest="f" * 64,
        reason="Do not make this assignment.",
    )

    results: Sequence[httpx.Response | BaseException | None] = await asyncio.gather(
        proposal_api.save(child), proposal_api.reject(parent, reject), return_exceptions=True
    )

    response: httpx.Response = next(item for item in results if isinstance(item, httpx.Response))
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        persisted: ProposalRecord = await store.get(parent.view.proposal_id)
        if response.status_code == 200:
            assert persisted.view.status == "rejected"
            error: BaseException = next(item for item in results if isinstance(item, BaseException))
            assert isinstance(error, ArchitectureFailure)
            assert error.code == "proposal_state_conflict"
            assert await store.messages(proposal_api.chat_id) == (parent.view.message_id,)
        else:
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "proposal_state_conflict"
            assert persisted.view.status == "superseded"
            assert (
                await store.get(child.view.proposal_id)
            ).command.feedback == "Compare independent worker maintenance."
            assert set(await store.messages(proposal_api.chat_id)) == {
                parent.view.message_id,
                child.view.message_id,
            }


async def test_cancel_survives_reload_and_late_finish_cannot_revive_card(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    await proposal_api.save(record)
    command: ProposalCommand = ProposalCommand(operation_id=uuid4(), expected_version=7)
    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{record.view.proposal_id}/cancel",
        json=command.model_dump(mode="json"),
    )
    assert response.status_code == 200, response.text
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert not await store.finish(ready_record(record))
    reloaded: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{record.view.proposal_id}"
    )
    assert reloaded.status_code == 200, reloaded.text
    assert reloaded.json()["status"] == "cancelled"
    assert reloaded.json()["candidate_digest"] is None
    assert reloaded.json()["diff"] == []


async def test_cancel_and_finish_race_preserves_winning_result(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    await proposal_api.save(record)
    command: ProposalCommand = ProposalCommand(operation_id=uuid4(), expected_version=7)

    async def finish() -> bool:
        store: SqlAlchemyProposalStore
        async with proposal_stores(proposal_api.resources.sessions).open() as store:
            return await store.finish(ready_record(record))

    results: tuple[httpx.Response, bool] = await asyncio.gather(
        proposal_api.client.post(
            f"{proposal_api.root}/proposals/{record.view.proposal_id}/cancel",
            json=command.model_dump(mode="json"),
        ),
        finish(),
    )

    response: httpx.Response = results[0]
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        persisted: ProposalRecord = await store.get(record.view.proposal_id)
        if results[1]:
            assert persisted == ready_record(record)
            assert response.status_code == 409, response.text
            assert response.json()["code"] in {
                "proposal_state_conflict",
                "proposal_review_conflict",
            }
        else:
            assert response.status_code == 200, response.text
            assert persisted.view.status == "cancelled"
            assert persisted.candidate_json is None
            assert persisted.response_json is None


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
        view=record.view.model_copy(
            update={
                "status": "failed",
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
        ),
    )
    await proposal_api.save(record)
    url: str = f"{proposal_api.root}/proposals/{record.view.proposal_id}"
    first: httpx.Response = await proposal_api.client.get(url)
    assert first.status_code == 200, first.text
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
