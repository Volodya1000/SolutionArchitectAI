from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.data_flows import REFERENCE, REFERENCE_FLOW, data_model
from backend.test_helpers.workers import chat_worker
from solution_architect_ai.application.internal.architecture.serialization import (
    digest_text,
)
from solution_architect_ai.application.internal.context.discussion.discussion_context_builder import (
    DiscussionContextBuilder,
)
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.models.inbound.chat_dto import (
    ChatView,
    MessageView,
    ModelStatus,
    RunView,
    StartRun,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.discussion_models import (
    CreateDiscussion,
    DiscussionView,
    ModelDataSubject,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    StoredParse,
    UploadDocument,
)
from solution_architect_ai.application.models.outbound.chat_models import Chunk, PendingRun
from solution_architect_ai.application.protocols.outbound.chat_protocols import ChatStore
from solution_architect_ai.application.services.task_conversation_services import (
    TaskConversationFactory,
    TaskConversationServices,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Attribute
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import DocumentFragment
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker
from solution_architect_ai.infrastructure.workers.task_workers import TaskWorkerSupervisor
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext
from tools.diagram_demo_model import demo_model

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
ORIGINAL: Final[str] = "Directory delivered daily in 06:00-07:00 from the primary vault.\n"


class RecordingDataModel:
    def __init__(self) -> None:
        self.requests: list[list[MessageView]] = []

    async def status(self) -> ModelStatus:
        return ModelStatus(model="data-recording", available=True)

    @asynccontextmanager
    async def stream(self, messages: list[MessageView]) -> AsyncGenerator[AsyncIterator[Chunk]]:
        self.requests.append(messages)

        async def chunks() -> AsyncGenerator[Chunk]:
            yield Chunk(text="Pinned historical data explained.", finish="stop")

        yield chunks()


@dataclass(frozen=True)
class ModelDiscussionCase:
    source: DraftDiagramSource
    command: CreateDiscussion
    chat: ChatView
    model: ArchitectureModel


async def seed_discussion(
    resources: PublicationResources, services: TaskConversationServices
) -> ModelDiscussionCase:
    async def chunks() -> AsyncGenerator[bytes]:
        yield ORIGINAL.encode()

    version: DocumentVersionView = await services.documents.upload(
        UploadDocument(operation_id=uuid4(), filename="data-context.md", mime_type="text/markdown"),
        chunks(),
    )
    await services.documents.get_parsed_document(version.version_id)
    parsed: StoredParse = await services.documents.get_parse_in_workspace(
        version.version_id, resources.scope.workspace_id
    )
    fragment: DocumentFragment = parsed.document.fragments[0]
    pin: SourcePin = SourcePin(
        id=evidence_identity(
            version.file_id,
            version.version_id,
            version.sha256,
            fragment.fragment_id,
            fragment.locator,
            fragment.text,
        ),
        document_id=version.file_id,
        version_id=version.version_id,
        sha256=version.sha256,
        fragment_id=fragment.fragment_id,
        locator=fragment.locator,
        quote=fragment.text,
        parser_version=parsed.document.parser_version,
        parse_digest=parsed.digest,
        evidence_status=EvidenceStatus.VERIFIED,
    )
    model: ArchitectureModel = data_model(
        demo_model(resources.scope.workspace_id, resources.binding.task_id)
    )
    model = replace(
        model,
        sources=(pin,),
        objects=tuple(
            replace(item, provenance=replace(item.provenance, source_ids=(pin.id,)))
            for item in model.objects
        ),
        relationships=tuple(
            replace(item, provenance=replace(item.provenance, source_ids=(pin.id,)))
            for item in model.relationships
        ),
    )
    await resources.save_model(model, 0)
    draft_json: str = resources.drafts.codec.encode(model)
    source: DraftDiagramSource = DraftDiagramSource(version=1, digest=digest_text(draft_json))
    command: CreateDiscussion = CreateDiscussion(
        operation_id=uuid4(),
        subject=ModelDataSubject(
            kind="model_data", source=source, subject_id=REFERENCE_FLOW, view_id=model.views[0].id
        ),
    )
    chat: ChatView = await services.discussions.create(command)
    return ModelDiscussionCase(source, command, chat, model)


async def record_model_request(
    resources: PublicationResources, services: TaskConversationServices, case: ModelDiscussionCase
) -> list[MessageView]:
    # Join the application's polling workers before executing this explicit recording
    # worker; otherwise two real consumers can race for the same queued run.
    supervisor: TaskWorkerSupervisor = await resources.app.state.dishka_container.get(
        TaskWorkerSupervisor
    )
    supervisor.stopping.set()
    await resources.app.state.worker_tasks[0]
    stores: SqlAlchemyStoreContext[SqlAlchemyStore] = SqlAlchemyStoreContext(
        resources.sessions, partial(SqlAlchemyStore, task_id=resources.binding.task_id)
    )
    model: RecordingDataModel = RecordingDataModel()
    worker: RunWorker = chat_worker(
        stores,
        model,
        GenerationPolicy(
            concurrency=1, deadline=30, retries=0, requests=1, backoff=0, input_budget=50000
        ),
        LangChainTokenCounter(2),
        DiscussionContextBuilder(
            services.discussions,
            services.discussions.discussion_store_context,
            services.discussions.clarification_service,
            services.discussions.decision_memory,
        ),
    )
    store: ChatStore
    async with stores.open() as store:
        started: RunView = await store.start(
            case.chat.id,
            StartRun(command_id=uuid4(), content="Explain this pinned schedule and storage."),
            "data-recording",
            "test",
        )
    await worker.execute(
        PendingRun(id=started.id, status=RunStatus.QUEUED, created_at=started.created_at)
    )
    assert len(model.requests) == 1
    return model.requests[0]


async def test_pinned_data_discussion_reloads_historical_properties_sources_and_real_model_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        factory: TaskConversationFactory = await resources.app.state.dishka_container.get(
            TaskConversationFactory
        )
        services: TaskConversationServices = await factory.for_task(
            resources.binding.task_id, write=True
        )
        case: ModelDiscussionCase = await seed_discussion(resources, services)
        assert await services.discussions.create(case.command) == case.chat
        changed: ArchitectureModel = replace(
            case.model,
            relationships=tuple(
                replace(item, attributes=(Attribute("transfer_window", "10:00-11:00"),))
                if item.id == REFERENCE_FLOW
                else item
                for item in case.model.relationships
            ),
        )
        await resources.save_model(changed, 1)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=resources.app), base_url="http://test"
        ) as client:
            header: httpx.Response = await client.get(
                f"/api/tasks/{resources.binding.task_id}/chats/{case.chat.id}/discussion"
            )
        assert header.status_code == 200, header.text
        view: DiscussionView = DiscussionView.model_validate(header.json())
        assert view.model_source == case.source
        assert view.model_subject_id == REFERENCE_FLOW
        query: dict[str, list[str]] = parse_qs(urlparse(view.backlink).query)
        assert query["view"] == [str(case.model.views[0].id)]
        assert query["relation"] == [str(REFERENCE_FLOW)]
        assert DraftDiagramSource.model_validate_json(query["snapshot"][0]) == case.source
        messages: list[MessageView] = await record_model_request(resources, services, case)
        content: str = "\n".join(message.content for message in messages)
        assert "06:00-07:00" in content
        assert "Windows-1251" in content
        assert "Хранилище отчётов" in content
        assert ORIGINAL.strip() in content
        assert "10:00-11:00" not in content
        assert "Daily upload" not in content
        assert str(REFERENCE) in content
