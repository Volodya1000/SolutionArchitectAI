import asyncio
import json
from hashlib import sha256
from typing import Final, Never
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import BaseModel, TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_analysis_http import complete_reporting_analysis
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalChoices,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest
from solution_architect_ai.domain.architecture.model import Decision
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.persistence.architecture.models import CatalogImportRow
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow, ProposalRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
MESSAGE_IDS: Final[TypeAdapter[tuple[UUID, ...]]] = TypeAdapter(tuple[UUID, ...])
TASK: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}"
ROOT: Final[str] = f"/api/tasks/{DEFAULT_TASK_ID}/architecture-draft"


async def imported_basis(client: httpx.AsyncClient, task: str = TASK) -> DraftView:
    version: DocumentVersionView
    run: ExtractionView
    version, run = await complete_reporting_analysis(client, root=task)
    assert version.version_id in {
        source.version_id for item in run.requirements for source in item.sources
    }
    review: ClarificationView = ClarificationView.model_validate_json(
        (await client.get(f"{task}/extractions/{run.id}/clarifications")).content
    )
    response: httpx.Response = await client.post(
        f"{task}/architecture-draft/import-analysis",
        json={
            "operation_id": str(uuid4()),
            "expected_version": 0,
            "run_id": str(run.id),
            "expected_cycle": review.cycle,
            "expected_resume_version": review.resume_version,
        },
    )
    assert response.status_code == 200, response.text
    return DraftView.model_validate_json(response.content)


def catalog_payload(draft: DraftView) -> dict[str, object]:
    assert draft.model is not None
    assert draft.model.analysis is not None
    assert draft.canonical_json
    return {
        "operation_id": str(uuid4()),
        "expected_version": draft.version,
        "expected_digest": sha256(draft.canonical_json.encode()).hexdigest(),
        "expected_analysis_id": str(draft.model.analysis.run_id),
        "expected_cycle": draft.model.analysis.cycle,
        "catalog": {"objects": [{"id": str(UUID(int=201)), "name": "Архив", "kind": "system"}]},
        "view_name": "Архив документов",
        "object_ids": [str(UUID(int=201))],
    }


async def test_catalog_api_saves_first_view_and_replays_original_receipt_after_later_edit(
    analysis_client: httpx.AsyncClient, analysis_sessions: async_sessionmaker[AsyncSession]
) -> None:
    basis: DraftView = await imported_basis(analysis_client)
    payload: dict[str, object] = catalog_payload(basis)
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        analysis_client.post(f"{ROOT}/import-catalog", json=payload),
        analysis_client.post(f"{ROOT}/import-catalog", json=payload),
    )
    response: httpx.Response = responses[0]
    assert response.status_code == 200, response.text
    assert responses[1].status_code == 200, responses[1].text
    assert responses[1].json() == response.json()
    catalog: DraftView = DraftView.model_validate_json(response.content)
    assert catalog.version == basis.version + 1
    assert catalog.model is not None
    assert basis.model is not None
    assert catalog.model.analysis == basis.model.analysis
    assert catalog.model.requirements == basis.model.requirements
    assert catalog.model.sources == basis.model.sources
    assert tuple(item.name for item in catalog.model.objects) == ("Архив",)
    assert tuple(item.name for item in catalog.model.views) == ("Архив документов",)
    edited: httpx.Response = await analysis_client.post(
        f"{ROOT}/commands",
        json={
            "expected_version": catalog.version,
            "commands": [
                {
                    "kind": "rename_object",
                    "object_id": str(UUID(int=201)),
                    "name": "Архив после правки",
                }
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    replay: httpx.Response = await analysis_client.post(f"{ROOT}/import-catalog", json=payload)
    assert replay.status_code == 200
    assert replay.json() == response.json()
    assert (await analysis_client.get(ROOT)).json()["version"] == catalog.version + 1
    payload["view_name"] = "Иное содержимое той же команды"
    conflict: httpx.Response = await analysis_client.post(f"{ROOT}/import-catalog", json=payload)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "operation_conflict"
    session: AsyncSession
    async with analysis_sessions() as session:
        assert await session.scalar(select(func.count()).select_from(CatalogImportRow)) == 1


@pytest.mark.parametrize("defect", ["digest", "cycle", "missing_owner", "unknown_view"])
async def test_invalid_catalog_or_stale_basis_does_not_create_revision(
    analysis_client: httpx.AsyncClient, defect: str
) -> None:
    basis: DraftView = await imported_basis(analysis_client)
    payload: dict[str, object] = catalog_payload(basis)
    if defect == "digest":
        payload["expected_digest"] = "0" * 64
    elif defect == "cycle":
        payload["expected_cycle"] = 99
    elif defect == "missing_owner":
        payload["catalog"] = {
            "objects": [
                {
                    "id": str(UUID(int=201)),
                    "name": "Ошибка владельца",
                    "kind": "component",
                    "owner_id": str(uuid4()),
                }
            ]
        }
    else:
        payload["object_ids"] = [str(uuid4())]
    response: httpx.Response = await analysis_client.post(f"{ROOT}/import-catalog", json=payload)
    assert response.status_code == 409, response.text
    expected_code: str = {
        "digest": "draft_version_conflict",
        "cycle": "analysis_version_conflict",
        "missing_owner": "catalog_invalid",
        "unknown_view": "catalog_invalid",
    }[defect]
    assert response.json()["code"] == expected_code
    assert (await analysis_client.get(ROOT)).json() == basis.model_dump(mode="json")


async def new_task(client: httpx.AsyncClient) -> str:
    project: str = (await client.get("/api/projects")).json()[0]["project_id"]
    task: httpx.Response = await client.post(
        f"/api/projects/{project}/tasks",
        json={"operation_id": str(uuid4()), "title": "Проверка первого проекта"},
    )
    assert task.status_code == 201, task.text
    return f"/api/tasks/{task.json()['task_id']}"


async def first_review(client: httpx.AsyncClient, basis: DraftView, task: str) -> ProposalView:
    assert basis.model
    assert basis.model.analysis
    chat: httpx.Response = await client.post(f"{task}/chats", json={"title": "Первый проект"})
    assert chat.status_code == 201, chat.text
    path: str = f"{task}/chats/{chat.json()['id']}"
    choices: httpx.Response = await client.get(f"{path}/proposal-choices")
    assert choices.status_code == 200, choices.text
    pins: ProposalChoices = ProposalChoices.model_validate_json(choices.content)
    start: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": basis.version,
        "expected_digest": pins.base_digest,
        "expected_base_head": pins.base_head,
        "expected_observed_head": pins.observed_head,
        "design_scope": "initial_architecture",
        "analysis_digest": basis.model.analysis.digest,
        "confirm_evidence": True,
    }
    result: httpx.Response = await client.post(f"{path}/proposals", json=start)
    assert result.status_code == 202, result.text
    assert (await client.post(f"{path}/proposals", json=start)).json() == result.json()
    url: str = f"{task}/proposals/{result.json()['proposal_id']}"
    parent: ProposalView = await reviewed_card(client, url)
    assert parent.status == "ready", parent.diagnostics
    assert (await client.post(f"{path}/proposals", json=start)).json() == result.json()
    different: httpx.Response = await client.post(
        f"{path}/proposals", json=start | {"analysis_digest": "0" * 64}
    )
    assert different.status_code == 409
    assert different.json()["code"] == "proposal_operation_conflict"
    assert parent.first_design
    assert "accept" not in parent.actions
    assert (await client.post(f"{url}/accept", json=accept_payload(parent))).status_code == 409
    start.update(
        operation_id=str(uuid4()),
        selection={
            "parent_id": str(parent.proposal_id),
            "review_digest": parent.review_digest,
            "keep": ["system", "intake", "archive", "document", "save", "delivery"],
            "edits": [
                {
                    "key": "archive",
                    "name": "Хранилище оригиналов",
                    "purpose": "Хранит каждый оригинал для сверки.",
                }
            ],
            "consent": [True],
        },
    )
    selected: httpx.Response = await client.post(f"{path}/proposals", json=start)
    assert selected.status_code == 202, selected.text
    assert (await client.post(f"{path}/proposals", json=start)).json() == selected.json()
    assert (await client.get(url)).json()["status"] == "superseded"
    child: ProposalView = ProposalView.model_validate_json(
        (await client.get(f"{task}/proposals/{selected.json()['proposal_id']}")).content
    )
    assert child.status == "ready", child.diagnostics
    assert "accept" in child.actions
    assert child.parent_proposal_id == parent.proposal_id
    assert child.view_id == parent.view_id
    return child


async def test_generated_alternative_preserves_parent_and_pins_current_review(
    analysis_client: httpx.AsyncClient,
) -> None:
    client: httpx.AsyncClient = analysis_client
    task: str = await new_task(client)
    basis: DraftView = await imported_basis(client, task)
    assert basis.model
    assert basis.model.analysis
    parent: ProposalView = await first_review(client, basis, task)
    path: str = f"{task}/chats/{parent.chat_id}/proposals"
    command: dict[str, object] = {
        "operation_id": str(uuid4()),
        "expected_version": parent.base_version,
        "expected_digest": parent.base_digest,
        "expected_base_head": parent.base_head,
        "expected_observed_head": parent.observed_head,
        "design_scope": "initial_architecture",
        "analysis_digest": basis.model.analysis.digest,
        "confirm_evidence": True,
        "change": {
            "parent_id": str(parent.proposal_id),
            "review_digest": parent.review_digest,
            "instruction": "Сравните предыдущий вариант и новый проект.",
        },
    }
    alternative: ProposalView = await dialogue_card(client, path, task, command)
    assert alternative.status == "ready", alternative.diagnostics
    assert alternative.parent_proposal_id == parent.proposal_id
    assert alternative.view_id != parent.view_id
    assert alternative.base_digest == parent.base_digest
    assert alternative.requirement.model_dump()["previous"]["source"] == "proposal"
    original: ProposalView = await reviewed_card(client, f"{task}/proposals/{parent.proposal_id}")
    assert original.status == "ready"
    assert original.review_digest == parent.review_digest


def accept_payload(proposal: ProposalView) -> dict[str, object]:
    return {
        "operation_id": str(uuid4()),
        "expected_version": proposal.base_version,
        "expected_review_digest": proposal.review_digest,
    }


async def test_first_design_rollback_then_concurrent_replay(
    analysis_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    task: str = await new_task(analysis_client)
    basis: DraftView = await imported_basis(analysis_client, task)
    child: ProposalView = await first_review(analysis_client, basis, task)
    url: str = f"{task}/proposals/{child.proposal_id}/accept"
    body: dict[str, object] = accept_payload(child)
    original = SqlAlchemyProposalStore.decision

    async def interrupt(
        store: SqlAlchemyProposalStore,
        view: ProposalView,
        operation_id: UUID,
        digest: str,
        action: ProposalAction,
    ) -> None:
        await original(store, view, operation_id, digest, action)
        raise RuntimeError("after receipt")

    with monkeypatch.context() as patch:
        patch.setattr(SqlAlchemyProposalStore, "decision", interrupt)
        with pytest.raises(RuntimeError, match="after receipt"):
            await analysis_client.post(url, json=body)
    assert (await analysis_client.get(f"{task}/architecture-draft")).json() == basis.model_dump(
        mode="json"
    )
    responses: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        analysis_client.post(url, json=body), analysis_client.post(url, json=body)
    )
    assert responses[0].status_code == responses[1].status_code == 200
    assert responses[0].json() == responses[1].json()
    receipt: ProposalView = ProposalView.model_validate_json(responses[0].content)
    assert receipt.accepted_version == basis.version + 1
    assert receipt.accepted_digest == child.candidate_digest
    assert receipt.decision_audit
    assert receipt.review_digest == child.review_digest
    current: DraftView = DraftView.model_validate_json(
        (await analysis_client.get(f"{task}/architecture-draft")).content
    )
    assert current.version == receipt.accepted_version
    assert current.model
    assert current.canonical_json
    assert sha256(current.canonical_json.encode()).hexdigest() == child.candidate_digest
    assert len(current.model.objects) == 4
    assert len(current.model.relationships) == 2
    assert {o.name for o in current.model.objects} == {
        "Обработка поручений",
        "Приём документов",
        "Хранилище оригиналов",
        "Поручение",
    }
    assert (await analysis_client.post(url, json=body | {"reason": "changed"})).status_code == 409


async def test_new_document_blocks_review_and_acceptance(
    analysis_client: httpx.AsyncClient,
) -> None:
    task: str = await new_task(analysis_client)
    basis: DraftView = await imported_basis(analysis_client, task)
    child: ProposalView = await first_review(analysis_client, basis, task)
    assert basis.model
    assert basis.model.analysis
    document: UUID = basis.model.analysis.sources[0].document_id
    uploaded: httpx.Response = await analysis_client.post(
        f"{task}/documents/{document}/versions",
        params={"operation_id": str(uuid4()), "filename": "reporting-system.md"},
        content=b"New reporting rules",
        headers={"content-type": "text/markdown"},
    )
    assert uploaded.status_code == 201, uploaded.text
    url: str = f"{task}/proposals/{child.proposal_id}"
    assert (await analysis_client.get(url)).json()["status"] == "stale"
    stale: httpx.Response = await analysis_client.post(f"{url}/accept", json=accept_payload(child))
    assert stale.status_code == 200
    assert stale.json()["status"] == "stale"
    assert (await analysis_client.get(f"{task}/architecture-draft")).json() == basis.model_dump(
        mode="json"
    )


async def reviewed_card(client: httpx.AsyncClient, url: str) -> ProposalView:
    async with asyncio.timeout(30):
        while True:
            if (await client.get(f"{url}/status")).json()["status"] != "running":
                break
            await asyncio.sleep(0.05)
    response: httpx.Response = await client.get(url)
    assert response.status_code == 200, response.text
    return ProposalView.model_validate_json(response.content)


async def dialogue_card(
    client: httpx.AsyncClient, path: str, task: str, body: dict[str, object]
) -> ProposalView:
    response: httpx.Response = await client.post(path, json=body)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "running"
    assert (await client.post(path, json=body)).json() == response.json()
    url: str = f"{task}/proposals/{response.json()['proposal_id']}"
    return await reviewed_card(client, url)


async def accepted_first_design(
    client: httpx.AsyncClient, task: str
) -> tuple[ProposalView, ProposalChoices, DraftView]:
    first: ProposalView = await first_review(client, await imported_basis(client, task), task)
    accepted: httpx.Response = await client.post(
        f"{task}/proposals/{first.proposal_id}/accept", json=accept_payload(first)
    )
    assert accepted.status_code == 200
    chat: str = f"{task}/chats/{first.chat_id}"
    pins: ProposalChoices = ProposalChoices.model_validate_json(
        (await client.get(f"{chat}/proposal-choices")).content
    )
    basis: DraftView = DraftView.model_validate_json(
        (await client.get(f"{task}/architecture-draft")).content
    )
    return first, pins, basis


async def dialogue_request(client: httpx.AsyncClient, task: str) -> tuple[str, dict[str, object]]:
    first: ProposalView
    pins: ProposalChoices
    basis: DraftView
    first, pins, basis = await accepted_first_design(client, task)
    chat: str = f"{task}/chats/{first.chat_id}"
    assert basis.model
    flow: UUID = next(r.id for r in basis.model.relationships if r.semantics.interaction_id)
    return f"{chat}/proposals", {
        "design_scope": "architecture_dialogue",
        "operation_id": str(uuid4()),
        "expected_version": pins.base_version,
        "expected_digest": pins.base_digest,
        "expected_base_head": pins.base_head,
        "expected_observed_head": pins.observed_head,
        "analysis_digest": pins.analysis_digest,
        "confirm_evidence": True,
        "view_id": str(first.view_id),
        "projection": "data",
        "subject_id": str(flow),
        "intent": "explain",
        "request_text": "Почему нужен этот поток?",
    }


async def failed_update(
    client: httpx.AsyncClient,
    path: str,
    task: str,
    body: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> ProposalView:
    calls: int = 0

    async def unavailable(
        _model: LangChainStructuredModel, _request: StructuredRequest, _schema: type[BaseModel]
    ) -> Never:
        nonlocal calls
        calls += 1
        raise StructuredGenerationFailure(StructuredErrorCode.UNAVAILABLE, retryable=True)

    with monkeypatch.context() as adapter:
        adapter.setattr(LangChainStructuredModel, "invoke", unavailable)
        failed: ProposalView = await dialogue_card(client, path, task, body)
        assert failed.status == "failed"
        assert failed.diagnostics == ("unavailable",)
        assert await dialogue_card(client, path, task, body) == failed
        assert calls == 2
    return failed


async def test_failed_update_replays_then_retries_without_overwriting_the_accepted_design(
    analysis_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client: httpx.AsyncClient = analysis_client
    task: str = await new_task(client)
    first: ProposalView
    pins: ProposalChoices
    before: DraftView
    first, pins, before = await accepted_first_design(client, task)
    draft: str = f"{task}/architecture-draft"
    path: str = f"{task}/chats/{first.chat_id}/proposals"
    existing: tuple[UUID, ...] = MESSAGE_IDS.validate_json((await client.get(path)).content)
    assert pins.analysis_digest
    command: StartFirstDesign = StartFirstDesign(
        design_scope="initial_architecture",
        operation_id=uuid4(),
        expected_version=pins.base_version,
        expected_digest=pins.base_digest,
        expected_base_head=pins.base_head,
        expected_observed_head=pins.observed_head,
        analysis_digest=pins.analysis_digest,
        confirm_evidence=True,
        replace_existing=True,
    )
    body: dict[str, object] = command.model_dump(mode="json")
    failed: ProposalView = await failed_update(client, path, task, body, monkeypatch)
    assert DraftView.model_validate_json((await client.get(draft)).content) == before

    retried: ProposalView = await dialogue_card(
        client, path, task, body | {"operation_id": str(uuid4())}
    )
    assert retried.status == "ready", retried.diagnostics
    assert retried.proposal_id != failed.proposal_id
    assert isinstance(retried.requirement, FirstDesignBasis)
    assert isinstance(failed.requirement, FirstDesignBasis)
    assert retried.requirement.namespace == retried.proposal_id
    assert retried.requirement.digest == failed.requirement.digest == pins.analysis_digest
    assert retried.requirement.previous == failed.requirement.previous
    assert retried.requirement.previous
    assert retried.requirement.previous.source == "draft"
    assert "Хранилище оригиналов" in {item.name for item in retried.requirement.previous.objects}
    after: tuple[UUID, ...] = MESSAGE_IDS.validate_json((await client.get(path)).content)
    assert set(after) == {*existing, failed.proposal_id, retried.proposal_id}
    assert DraftView.model_validate_json((await client.get(draft)).content) == before


async def test_dialogue_review_and_atomic_race(analysis_client: httpx.AsyncClient) -> None:
    task: str = await new_task(analysis_client)
    path: str
    question: dict[str, object]
    path, question = await dialogue_request(analysis_client, task)
    draft: str = f"{task}/architecture-draft"
    before: httpx.Response = await analysis_client.get(draft)
    answer: ProposalView = await dialogue_card(analysis_client, path, task, question)
    assert answer.status == "already_accounted", answer.diagnostics
    assert not answer.diff
    assert answer.evidence
    change: dict[str, object] = question | {
        "operation_id": str(uuid4()),
        "intent": "change",
        "request_text": "Уточнить подтверждение передачи",
    }
    parent: ProposalView = await dialogue_card(analysis_client, path, task, change)
    assert parent.status == "ready", parent.diagnostics
    reject: str = f"{task}/proposals/{parent.proposal_id}/reject"
    assert (
        await analysis_client.post(reject, json=accept_payload(parent) | {"reason": "нет"})
    ).status_code == 422
    assert (
        await analysis_client.post(
            reject, json=accept_payload(parent) | {"reason": "После сверки оригинала"}
        )
    ).status_code == 200
    assert (await analysis_client.get(draft)).json() == before.json()
    child: ProposalView = await dialogue_card(
        analysis_client,
        path,
        task,
        change | {"operation_id": str(uuid4()), "parent_proposal_id": str(parent.proposal_id)},
    )
    assert child.status == "ready", child.diagnostics
    assert any(d.subject and "После сверки оригинала" in d.subject.after for d in child.diff)
    assert {d.subject.projection for d in child.diff if d.subject} == {"data", "interactions"}
    assert child.dialogue_plan
    other: ProposalView = await dialogue_card(
        analysis_client, path, task, change | {"operation_id": str(uuid4())}
    )
    url: str = f"{task}/proposals/{child.proposal_id}/accept"
    cmd: dict[str, object] = accept_payload(child)
    receipts: tuple[httpx.Response, httpx.Response] = await asyncio.gather(
        analysis_client.post(url, json=cmd), analysis_client.post(url, json=cmd)
    )
    assert receipts[0].status_code == 200
    assert receipts[0].json() == receipts[1].json()
    assert receipts[0].json()["accepted_digest"] == child.candidate_digest
    assert (await analysis_client.get(f"{task}/proposals/{other.proposal_id}")).json()[
        "status"
    ] == "stale"
    assert (await analysis_client.get(draft)).json()["version"] == 3
    assert (await analysis_client.get(f"{draft}/revisions/2")).json() == before.json()


async def manual_dialogue_request(
    client: httpx.AsyncClient, task: str, operation: UUID
) -> tuple[str, dict[str, object]]:
    path: str
    body: dict[str, object]
    path, body = await dialogue_request(client, task)
    body["intent"] = "change"
    parent: ProposalView = await dialogue_card(client, path, task, body)
    assert parent.dialogue_plan
    command: dict[str, object] = body | {
        "parent_proposal_id": str(parent.proposal_id),
        "operation_id": str(operation),
        "adjustment": {
            "review_digest": parent.review_digest,
            "edits": [
                {"key": item.key, "refs": item.refs, "purpose": item.purpose}
                for item in parent.dialogue_plan.items
                if item.included
            ],
            "rationale": "Сверка до загрузки",
            "alternative": "Отложенная проверка",
            "consequences": "Дополнительная задержка",
            "assumptions": [],
            "unknowns": [],
        },
    }
    return path, command


@pytest.mark.parametrize("decision", ["accept", "reject"])
async def test_manual_dialogue_replays_stored_start_after_decision(
    analysis_client: httpx.AsyncClient,
    analysis_sessions: async_sessionmaker[AsyncSession],
    decision: str,
) -> None:
    task: str = await new_task(analysis_client)
    operation: UUID = uuid4()
    path: str
    command: dict[str, object]
    path, command = await manual_dialogue_request(analysis_client, task, operation)
    start: httpx.Response = await analysis_client.post(path, json=command)
    assert start.status_code == 202, start.text
    assert start.json()["status"] == "ready"
    async with analysis_sessions() as session:
        stored: str = (
            await session.scalars(
                select(ProposalCommandRow.receipt_json).where(
                    ProposalCommandRow.operation_id == operation
                )
            )
        ).one()
    assert json.loads(stored) == start.json()
    assert (await analysis_client.post(path, json=command)).json() == start.json()
    url: str = f"{task}/proposals/{start.json()['proposal_id']}"
    child: ProposalView = await reviewed_card(analysis_client, url)
    assert child.status == "ready"
    assert str(child.parent_proposal_id) == command["parent_proposal_id"]
    payload: dict[str, object] = accept_payload(child)
    if decision == "reject":
        payload["reason"] = "Нужна другая проверка"
    assert (await analysis_client.post(f"{url}/{decision}", json=payload)).status_code == 200
    assert (await analysis_client.post(path, json=command)).json() == start.json()
    assert (
        await analysis_client.post(path, json=command | {"request_text": "Иначе"})
    ).status_code == 409
    async with analysis_sessions() as session:
        assert (
            await session.scalars(
                select(ProposalRow.id).where(ProposalRow.parent_id == child.parent_proposal_id)
            )
        ).one() == child.proposal_id
    draft: DraftView = DraftView.model_validate_json(
        (await analysis_client.get(f"{task}/architecture-draft")).content
    )
    assert draft.version == (3 if decision == "accept" else 2)
    assert draft.model
    reviewed: list[Decision] = [
        d for d in draft.model.decisions if d.proposal == "Сверка до загрузки"
    ]
    if decision == "accept":
        assert len(reviewed) == 1
        assert reviewed[0].provenance.kind == "manual"
        assert reviewed[0].provenance.author == "10000000-0000-4000-8000-000000000003"
    else:
        assert not reviewed
