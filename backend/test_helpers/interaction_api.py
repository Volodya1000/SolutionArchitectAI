"""Real source storage and public proposal commands with a controlled model boundary."""

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, replace
from hashlib import sha256
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, JsonValue

from backend.test_helpers.architecture_resources import PublicationResources
from backend.test_helpers.interactions import interaction_record
from backend.test_helpers.proposal_acceptance import acceptance_record
from backend.test_helpers.proposals import WORKSPACE
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
)
from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignInteractionProposal,
    DesignResponse,
    InterfaceOperation,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
    UploadDocument,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalChoices,
    ProposalCommand,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID


async def interaction_source_chunks(quote: str) -> AsyncGenerator[bytes]:
    yield quote.encode()


async def interaction_source(
    resources: PublicationResources, quote: str = "Load daily."
) -> SourcePin:
    documents: DocumentService = await resources.app.state.dishka_container.get(DocumentService)
    version: DocumentVersionView = await documents.upload(
        UploadDocument(
            operation_id=uuid4(), filename="interaction-source.txt", mime_type="text/plain"
        ),
        interaction_source_chunks(quote),
    )
    parsed: ParsedDocument = await documents.get_parsed_document(version.version_id)
    return SourcePin(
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
        fragment_id=parsed.fragments[0].fragment_id,
        locator=parsed.fragments[0].locator,
        quote=quote,
        parser_version=parsed.parser_version,
        parse_digest=parse_digest(parsed),
        evidence_status=EvidenceStatus.VERIFIED,
    )


class InteractionModelBoundary:
    def __init__(self, response: DesignResponse) -> None:
        self.response: DesignResponse = response
        self.calls: int = 0

    async def invoke[T: BaseModel](
        self, _model: LangChainStructuredModel, request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        self.calls += 1
        response: DesignResponse = self.response
        payload: JsonValue = JSON_ADAPTER.validate_json(request.messages[-1].content)
        assert isinstance(payload, dict)
        subject: JsonValue = payload.get("interaction_subject_id")
        if isinstance(subject, str):
            assert isinstance(response.result, DesignInteractionProposal)
            catalogue: JsonValue = payload["model"]
            assert isinstance(catalogue, dict)
            relationships: JsonValue = catalogue["relationships"]
            assert isinstance(relationships, dict)
            columns: JsonValue = relationships["columns"]
            rows: JsonValue = relationships["rows"]
            assert isinstance(columns, list)
            assert isinstance(rows, list)
            target: str = next(
                str(row[columns.index("target_id")])
                for row in rows
                if isinstance(row, list) and row[columns.index("kind")] == "interaction"
            )
            operation: InterfaceOperation = InterfaceOperation(
                tag="upsert_interface",
                local_key="reference-api",
                existing_ref=subject,
                name="Справочник HTTPS 8443",
                owner_ref=target,
                protocol="HTTPS",
                port=8443,
                security="TLS",
                evidence=tuple(response.result.rationale.evidence),
            )
            response = DesignResponse(
                result=DesignInteractionProposal.model_validate(
                    response.result.model_dump() | {"operations": [operation.model_dump()]}
                )
            )
        return StructuredResponse(text=response.model_dump_json(), finish_reason="stop")


@dataclass
class InteractionAPI:
    resources: PublicationResources
    client: httpx.AsyncClient
    chat_id: UUID
    blueprint: StartProposal
    boundary: InteractionModelBoundary

    @property
    def root(self) -> str:
        return f"/api/tasks/{self.resources.binding.task_id}"

    async def start(
        self,
        source: DraftDiagramSource,
        *,
        subject_id: UUID | None = None,
        view_id: UUID | None = None,
    ) -> ProposalView:
        command: StartProposal = StartProposal.model_validate(
            self.blueprint.model_dump()
            | {
                "operation_id": uuid4(),
                "expected_version": source.version,
                "expected_digest": source.digest,
                "interaction_subject_id": subject_id,
                "view_id": view_id or self.blueprint.view_id,
            }
        )
        response: httpx.Response = await self.client.post(
            f"{self.root}/chats/{self.chat_id}/proposals", json=command.model_dump(mode="json")
        )
        assert response.status_code == 202, response.text
        url: str = f"{self.root}/proposals/{response.json()['proposal_id']}"
        async with asyncio.timeout(10):
            while True:
                response = await self.client.get(url)
                assert response.status_code == 200, response.text
                view: ProposalView = ProposalView.model_validate(response.json())
                if view.status != "running":
                    assert view.status == "ready", view.diagnostics
                    return view
                await asyncio.sleep(0.02)

    async def decide(
        self, view: ProposalView, action: str, command: ProposalCommand
    ) -> httpx.Response:
        response: httpx.Response = await self.client.post(
            f"{self.root}/proposals/{view.proposal_id}/{action}",
            json=command.model_dump(mode="json"),
        )
        assert response.status_code == 200, response.text
        return response

    async def calls(self, source: DraftDiagramSource) -> ModelInteractions:
        response: httpx.Response = await self.client.post(
            self.root + "/model-interactions", json=source.model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        return ModelInteractions.model_validate(response.json())


def interaction_seed() -> tuple[ArchitectureModel, StartProposal, DesignResponse]:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(WORKSPACE, DEFAULT_TASK_ID, uuid4(), "c" * 40)
    record, base, _, response = interaction_record((record, base))
    model: ArchitectureModel = replace(
        base.model,
        sources=(),
        requirements=(),
        objects=tuple(
            replace(item, provenance=replace(item.provenance, source_ids=()))
            for item in base.model.objects
        ),
        relationships=tuple(
            replace(item, provenance=replace(item.provenance, source_ids=()))
            for item in base.model.relationships
        ),
    )
    return model, record.scoped_command, response


async def imported_interaction_analysis(
    resources: PublicationResources, client: httpx.AsyncClient, *, quote: str = "Load daily."
) -> DraftView:
    pin: SourcePin = await interaction_source(resources, quote)
    started: httpx.Response = await client.post(
        "/api/extractions",
        json={
            "operation_id": str(uuid4()),
            "version_ids": [str(pin.version_id)],
            "answer_history_mode": "new",
        },
    )
    assert started.status_code == 202, started.text
    run_id: str = started.json()["id"]
    async with asyncio.timeout(15):
        while True:
            status: httpx.Response = await client.get(f"/api/extractions/{run_id}")
            extraction: ExtractionView = ExtractionView.model_validate(status.json())
            if extraction.status in {"completed", "failed", "interrupted"}:
                assert extraction.status == "completed", extraction.error_code
                break
            await asyncio.sleep(0.02)
    clarification: ClarificationView = ClarificationView.model_validate(
        (await client.get(f"/api/extractions/{run_id}/clarifications")).json()
    )
    imported: httpx.Response = await client.post(
        f"/api/tasks/{resources.binding.task_id}/architecture-draft/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": run_id,
            "expected_cycle": clarification.cycle,
            "expected_resume_version": clarification.resume_version,
        },
    )
    assert imported.status_code == 200, imported.text
    return DraftView.model_validate(imported.json())


async def prepare_interaction_api(
    resources: PublicationResources,
    client: httpx.AsyncClient,
    seed: ArchitectureModel,
    command: StartProposal,
    response: DesignResponse,
) -> InteractionAPI:
    chat: httpx.Response = await client.post("/api/chats", json={"title": "Interaction lifecycle"})
    assert chat.status_code == 201
    chat_id: UUID = UUID(chat.json()["id"])
    draft: DraftView = await imported_interaction_analysis(resources, client)
    assert draft.model is not None
    draft = await resources.save_model(
        replace(
            draft.model,
            objects=seed.objects,
            relationships=seed.relationships,
            folders=seed.folders,
            views=seed.views,
            tree_order=seed.tree_order,
            scope=seed.scope,
        ),
        draft.version,
    )
    assert draft.model is not None
    assert draft.canonical_json is not None
    choices_response: httpx.Response = await client.get(
        f"/api/tasks/{resources.binding.task_id}/chats/{chat_id}/proposal-choices"
    )
    assert choices_response.status_code == 200, choices_response.text
    choices: ProposalChoices = ProposalChoices.model_validate(choices_response.json())
    blueprint: StartProposal = StartProposal.model_validate(
        command.model_dump()
        | {
            "expected_version": draft.version,
            "expected_digest": sha256(draft.canonical_json.encode()).hexdigest(),
            "expected_base_head": choices.base_head,
            "expected_observed_head": choices.observed_head,
            "requirement_id": draft.model.requirements[0].id,
            "requirement_revision": draft.model.requirements[0].revision,
        }
    )
    return InteractionAPI(resources, client, chat_id, blueprint, InteractionModelBoundary(response))


def reviewed_command(view: ProposalView) -> ProposalCommand:
    return ProposalCommand(
        operation_id=uuid4(),
        expected_version=view.base_version,
        expected_review_digest=view.review_digest,
        reason="Архитектор проверил синтетический вариант и выбрал другое решение.",
    )


def accepted_source(view: ProposalView) -> DraftDiagramSource:
    assert view.accepted_version is not None
    assert view.accepted_digest is not None
    return DraftDiagramSource(version=view.accepted_version, digest=view.accepted_digest)
