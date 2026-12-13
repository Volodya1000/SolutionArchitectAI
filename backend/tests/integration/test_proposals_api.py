import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposals import (
    WORKSPACE,
    proposal_record,
    proposal_stores,
    ready_record,
    running_record,
)
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    command_digest,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalCommand,
    ProposalRequirement,
    ProposalSource,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.publication_models import PublishDraft
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.infrastructure.concurrency.proposal_executor import (
    AsyncioProposalExecutor,
)
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
from solution_architect_ai.persistence.documents.document_models import ParsedDocumentRow
from solution_architect_ai.persistence.models import ChatRow, MessageRow
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from tools.design_demo import import_analysis, install_catalogue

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
                running_record(record),
                "1" * 64,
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
    monkeypatch.setenv("SAA_LLM__MODEL", "fake-chat")
    monkeypatch.setenv("SAA_LLM__CONTEXT_WINDOW", "65536")
    monkeypatch.setenv("SAA_LLM__OUTPUT_LIMIT", "4096")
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
    other: ProposalRecord = proposal_record(other_chat)
    await proposal_api.save(other)
    index: httpx.Response = await proposal_api.client.get(f"{proposal_api.root}/proposals")
    assert index.status_code == 200, index.text
    assert index.headers["cache-control"] == "private, no-store"
    assert index.json() == [
        {
            "proposal_id": str(item.view.proposal_id),
            "task_id": str(item.view.task_id),
            "chat_id": str(item.view.chat_id),
            "parent_proposal_id": None,
            "request_text": item.view.request_text,
            "status": "running",
            "base_version": 7,
            "base_digest": "a" * 64,
            "requirement": item.view.requirement.model_dump(mode="json"),
            "created_at": item.view.created_at.isoformat().replace("+00:00", "Z"),
        }
        for item in (other, record)
    ]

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
    assert first.json() == {
        "proposal_id": str(ready.view.proposal_id),
        "chat_id": str(proposal_api.chat_id),
        "parent_proposal_id": None,
        "status": "rejected",
    }
    card: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/proposals/{ready.view.proposal_id}"
    )
    assert card.json()["reason"] == "Keep ingestion separate from customer queries."
    assert card.json()["decision_actor_id"] == str(proposal_api.resources.actor.id)
    assert card.json()["decision_actor_name"] == proposal_api.resources.actor.name
    assert card.json()["decided_at"] is not None
    assert card.json()["actions"] == []
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(ready.view.proposal_id)
        assert saved == replace(
            ready,
            state=ProposalState.from_view(
                ready.view.model_copy(
                    update={
                        "status": ProposalStatus.REJECTED,
                        "reason": command.reason,
                        "decision_actor_id": proposal_api.resources.actor.id,
                        "decision_actor_name": proposal_api.resources.actor.name,
                        "decided_at": saved.view.decided_at,
                    }
                )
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


@pytest.mark.parametrize("bad_review", [False, True])
async def test_rejected_command_leaves_candidate_and_journal_unchanged(
    proposal_api: ProposalHttpCase, bad_review: bool
) -> None:
    ready: ProposalRecord = ready_record(proposal_record(proposal_api.chat_id))
    await proposal_api.save(ready)
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=ready.view.base_version,
        expected_review_digest="0" * 64 if bad_review else ready.view.review_digest,
        reason="Review supporting evidence" if bad_review else None,
    )
    response: httpx.Response = await proposal_api.reject(ready, command)
    expected: tuple[int, str, str] = (
        (409, "proposal_review_conflict", "Откройте точную карточку предложения ещё раз")
        if bad_review
        else (422, "proposal_reason_required", "Укажите причину отклонения")
    )
    assert response.status_code == expected[0], response.text
    assert response.json() == {"code": expected[1], "message": expected[2]}
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        assert await store.get(ready.view.proposal_id) == ready
        assert await store.replay(command.operation_id, "0" * 64) is None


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
        command=parent.scoped_command.model_copy(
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
            ).scoped_command.feedback == "Compare independent worker maintenance."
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


@pytest.fixture(name="prepared_proposal")
async def prepared_proposal_fixture(
    proposal_api: ProposalHttpCase,
) -> tuple[DraftView, StartProposal]:
    draft: DraftView = await install_catalogue(
        proposal_api.client, await import_analysis(proposal_api.client, 15)
    )
    response: httpx.Response = await proposal_api.client.get(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposal-choices"
    )
    assert response.is_success, response.text
    choices: ProposalChoices = ProposalChoices.model_validate_json(response.content)
    requirement: ProposalRequirement = next(
        item for item in choices.requirements if item.code == "R-01"
    )
    return draft, StartProposal(
        operation_id=uuid4(),
        request_text="Who should own daily ingestion? Explain the alternative.",
        expected_version=choices.base_version,
        expected_digest=choices.base_digest,
        expected_base_head=choices.base_head,
        expected_observed_head=choices.observed_head,
        requirement_id=requirement.id,
        requirement_revision=requirement.revision,
        view_id=choices.views[0].id,
        confirm_evidence=True,
    )


@pytest.mark.parametrize("publish_during_preparation", [False, True])
async def test_publication_of_same_draft_invalidates_confirmed_head_before_dispatch(
    proposal_api: ProposalHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
    monkeypatch: pytest.MonkeyPatch,
    publish_during_preparation: bool,
) -> None:
    draft, command = prepared_proposal
    assert command.expected_observed_head is not None
    publication: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=draft.version,
        expected_head=command.expected_observed_head,
        reason="Publish the draft whose picker is already open",
    )
    dispatched: list[UUID] = []

    def observe_dispatch(
        _executor: AsyncioProposalExecutor,
        proposal_id: UUID,
        _operation: Callable[[], Awaitable[None]],
    ) -> None:
        dispatched.append(proposal_id)

    monkeypatch.setattr(AsyncioProposalExecutor, "submit", observe_dispatch)
    if publish_during_preparation:
        original_load = ProposalPreflight.load

        async def publish_after_load(
            preflight: ProposalPreflight,
            *arguments: *tuple[int, str, EntityRevision, UUID],
        ) -> VerifiedProposalBase:
            base: VerifiedProposalBase = await original_load(preflight, *arguments)
            await proposal_api.resources.publish(publication)
            return base

        monkeypatch.setattr(ProposalPreflight, "load", publish_after_load)
    else:
        await proposal_api.resources.publish(publication)

    response: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals",
        json=command.model_dump(mode="json"),
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "proposal_base_changed"
    assert not dispatched
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.version == draft.version
    assert current.canonical_json == draft.canonical_json
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        != command.expected_observed_head
    )


async def test_revision_sends_actual_previous_choice_and_alternative_to_model(
    proposal_api: ProposalHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, command = prepared_proposal
    messages: list[str] = []
    original_invoke = LangChainStructuredModel.invoke

    async def capture_invoke[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        messages.append(request.messages[-1].content)
        return await original_invoke(model, request, schema)

    monkeypatch.setattr(LangChainStructuredModel, "invoke", capture_invoke)
    chat_url: str = f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals"
    parent: ProposalView = await submit_and_read(proposal_api, chat_url, command)
    assert parent.status == "ready", parent.diagnostics
    feedback: str = "Why did you prefer the proposed component to the previous alternative?"
    correction: StartProposal = StartProposal.model_validate(
        {
            **command.model_dump(),
            "operation_id": uuid4(),
            "parent_proposal_id": parent.proposal_id,
            "feedback": feedback,
        }
    )
    child: ProposalView = await submit_and_read(proposal_api, chat_url, correction)

    assert child.status == "ready", child.diagnostics
    assert child.parent_proposal_id == parent.proposal_id
    assert len(messages) == 2
    previous: dict[str, object] = json.loads(messages[-1])["previous_proposal"]
    assert previous["architect_comment"] == feedback
    assert previous["rationale"] == parent.rationale
    assert previous["alternative"] == parent.alternative
    assert "Загрузчик продаж" in json.dumps(previous["choice"], ensure_ascii=False)
    assert previous["changes"]
    assert previous["grounds"]


async def submit_and_read(
    api: ProposalHttpCase, chat_url: str, command: StartProposal
) -> ProposalView:
    response: httpx.Response = await api.client.post(chat_url, json=command.model_dump(mode="json"))
    assert response.status_code == 202, response.text
    proposal_id: str = response.json()["proposal_id"]
    url: str = f"{api.root}/proposals/{proposal_id}"
    async with asyncio.timeout(10):
        while True:
            response = await api.client.get(url)
            assert response.is_success, response.text
            result: ProposalView = ProposalView.model_validate_json(response.content)
            if result.status != "running":
                return result
            await asyncio.sleep(0.02)


async def test_supported_candidate_accepts_atomically_then_publishes_separately(
    proposal_api: ProposalHttpCase,
    prepared_proposal: tuple[DraftView, StartProposal],
) -> None:
    start: StartProposal = prepared_proposal[1]
    ready: ProposalView = await submit_and_read(
        proposal_api, f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals", start
    )
    assert ready.status == "ready", ready.diagnostics
    assert ready.diff
    before: str = await proposal_api.resources.repository.read_head(
        proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
    )
    command: ProposalCommand = ProposalCommand(
        operation_id=uuid4(),
        expected_version=ready.base_version,
        expected_review_digest=ready.review_digest,
    )
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        proposal_api.client.post(
            f"{proposal_api.root}/proposals/{ready.proposal_id}/accept",
            json=command.model_dump(mode="json"),
        ),
        proposal_api.client.post(
            f"{proposal_api.root}/proposals/{ready.proposal_id}/accept",
            json=command.model_dump(mode="json"),
        ),
    )
    assert responses[0].status_code == responses[1].status_code == 200
    assert responses[0].json() == responses[1].json()
    accepted: ProposalView = ProposalView.model_validate_json(responses[0].content)
    assert accepted.status == "accepted"
    assert accepted.accepted_version == ready.base_version + 1
    assert accepted.accepted_digest == ready.candidate_digest
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(ready.proposal_id)
        assert saved.view == accepted
    current: DraftView = await proposal_api.resources.drafts.get()
    assert current.version == ready.base_version + 1
    assert current.canonical_json == saved.candidate_json
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == before
    )
    publication: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=current.version,
            expected_head=before,
            reason="Publish the separately accepted supported candidate.",
        ).model_dump(mode="json"),
    )
    assert publication.status_code == 200, publication.text
    published_head: str = publication.json()["commit_sha"]
    assert published_head != before
    assert (
        await proposal_api.resources.repository.read_head(
            proposal_api.resources.scope, proposal_api.resources.binding.branch_ref or ""
        )
        == published_head
    )
    published: Revision = await proposal_api.resources.repository.read_revision(
        proposal_api.resources.scope, published_head
    )
    assert current.model is not None
    assert published.model.objects == current.model.objects
    assert published.model.decisions == current.model.decisions
    replay: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{ready.proposal_id}/accept",
        json=command.model_dump(mode="json"),
    )
    assert replay.status_code == 200, replay.text
    assert replay.json() == responses[0].json()
    assert (await proposal_api.resources.drafts.get()).version == current.version


async def test_legacy_start_and_decision_journal_replay_only_the_safe_receipt(
    proposal_api: ProposalHttpCase,
) -> None:
    record: ProposalRecord = proposal_record(proposal_api.chat_id)
    actor_id: UUID = proposal_api.resources.actor.id
    task_id: UUID = proposal_api.resources.binding.task_id
    start_digest: str = command_digest(
        actor_id, task_id, proposal_api.chat_id, "start", record.command
    )
    cancel: ProposalCommand = ProposalCommand(
        operation_id=uuid4(), expected_version=record.view.base_version
    )
    cancel_digest: str = command_digest(
        actor_id, task_id, proposal_api.chat_id, f"cancel/{record.view.proposal_id}", cancel
    )
    store: SqlAlchemyProposalStore
    async with proposal_stores(proposal_api.resources.sessions).open() as store:
        await store.claim(record, start_digest)
        store.session.add(
            ProposalCommandRow(
                workspace_id=WORKSPACE,
                operation_id=cancel.operation_id,
                proposal_id=record.view.proposal_id,
                action="cancel",
                payload_digest=cancel_digest,
                receipt_json=record.view.with_status(ProposalStatus.CANCELLED).model_dump_json(),
            )
        )

    start: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/chats/{proposal_api.chat_id}/proposals",
        json=record.command.model_dump(
            mode="json", exclude={"expected_base_head", "expected_observed_head"}
        ),
    )
    cancelled: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/proposals/{record.view.proposal_id}/cancel",
        json=cancel.model_dump(mode="json"),
    )

    common: dict[str, object] = {
        "proposal_id": str(record.view.proposal_id),
        "chat_id": str(proposal_api.chat_id),
        "parent_proposal_id": None,
    }
    assert start.status_code == 202, start.text
    assert start.json() == {**common, "status": "running"}
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json() == {**common, "status": "cancelled"}
