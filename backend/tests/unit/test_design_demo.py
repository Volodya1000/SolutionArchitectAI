from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from typing import Final
from uuid import UUID

import httpx
import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    ValidationView,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Attribute,
    Decision,
    DecisionStatus,
    Provenance,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_demo import SOURCE, TASK_ID, TASK_ROOT, DemoReport, prepare, print_report
from tools.design_demo_model import (
    DEMO_TITLE,
    build_demo_model,
    demo_id,
    fact_requirement,
)

WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")
NOW: Final[datetime] = datetime(2026, 12, 1, tzinfo=UTC)


def imported_model() -> ArchitectureModel:
    content: bytes = SOURCE.read_bytes()
    document: ParsedDocument = DocumentParser().parse(
        demo_id("document"), demo_id("version"), content, SOURCE.name, "text/markdown"
    )
    requirements: list[Requirement] = []
    pins: list[SourcePin] = []
    fragment: DocumentFragment
    for fragment in document.fragments:
        if not fragment.text.startswith(("| R-", "| ARCH-", "| CAT-")):
            continue
        code: str = fragment.text.split("|")[1].strip()
        pin: SourcePin = SourcePin(
            evidence_identity(
                document.file_id,
                document.version_id,
                document.sha256,
                fragment.fragment_id,
                fragment.locator,
                fragment.text,
            ),
            document.file_id,
            document.version_id,
            document.sha256,
            media_type="text/markdown",
            original_name=SOURCE.name,
            size_bytes=len(content),
            fragment_id=fragment.fragment_id,
            locator=fragment.locator,
            quote=fragment.text,
            parser_version=document.parser_version,
            parse_digest=parse_digest(document),
            evidence_status=EvidenceStatus.VERIFIED,
        )
        pins.append(pin)
        requirements.append(
            Requirement(
                demo_id(code),
                1,
                code,
                RequirementCategory.FUNCTIONAL,
                fragment.text,
                fragment.text,
                "needs_review",
                (pin,),
            )
        )
    return ArchitectureModel(
        WORKSPACE,
        "Imported analysis",
        sources=tuple(pins),
        requirements=tuple(requirements),
        analysis=AnalysisSnapshot(
            demo_id("analysis"),
            0,
            0,
            "d" * 64,
            tuple(EntityRevision(item.id, item.revision) for item in requirements),
            sources=tuple(pins),
            completed_at=NOW,
        ),
    )


def draft_view(model: ArchitectureModel, version: int = 9) -> DraftView:
    canonical: str = JsonArchitectureCodec().encode(model)
    return DraftView(
        task_id=TASK_ID,
        version=version,
        last_valid_version=version,
        raw_json=canonical,
        canonical_json=canonical,
        model=model,
        validation=ValidationView(valid=True, issues=()),
        author_id=demo_id("author"),
        author_name="Architect",
        created_at=NOW,
        base_head="b" * 40,
    )


def test_synthetic_catalogue_uses_imported_exact_facts_and_keeps_loader_off_view() -> None:
    imported: ArchitectureModel = imported_model()
    model: ArchitectureModel = build_demo_model(imported, TASK_ID)
    assert validate_model(model).valid
    assert model.analysis is imported.analysis
    assert model.requirements == imported.requirements
    assert model.sources == imported.sources
    assert len(model.objects) == 3
    assert {item.id for item in model.objects} == {
        demo_id("system"),
        demo_id("query-service"),
        demo_id("sales-loader"),
    }
    assert model.relationships == ()
    assert {node.object_id for node in model.views[0].nodes} == {
        demo_id("system"),
        demo_id("query-service"),
    }
    assert {item.name: item.value for item in model.objects[2].attributes} == {
        "role": "sales_ingestion",
        "responsibility": "Дневная загрузка продаж и догоняющая загрузка после сбоя",
        "deployment": "Независимое развёртывание и сопровождение",
    }
    assert model.objects[2].owner_id == demo_id("system")
    assert model.objects[2].provenance.kind == "source_fact"
    assert model.objects[2].provenance.requirement_refs == (
        EntityRevision(demo_id("CAT-LOADER"), 1),
    )
    assert model.objects[2].provenance.source_ids == (
        fact_requirement(imported, "CAT-LOADER").evidence[0].id,
    )
    assert model.rules[0].code == "ARCH-02"
    assert model.rules[0].formalization.expression == "sales_ingestion|user_query_serving"
    assert model.rules[0].formalization.validator_id == "component-responsibility-separation/v1"
    assert model.rules[0].evidence == fact_requirement(imported, "ARCH-02").evidence
    assert model.scope is not None
    assert (
        Attribute(f"responsibility_role:{demo_id('R-01')}", "sales_ingestion")
        in model.scope.context
    )
    assert model.decisions[0].status == DecisionStatus.ACCEPTED
    assert model.decisions[0].requirement_refs == (EntityRevision(demo_id("R-06"), 1),)


def test_demo_source_states_minute_exception_and_explicit_distinct_responsibilities() -> None:
    model: ArchitectureModel = imported_model()
    assert len(model.requirements) == 6
    selected: Requirement = fact_requirement(model, "R-01")
    assert "одной минуты" in selected.original_text
    assert "R-06" in selected.original_text
    assert "user_query_serving" in fact_requirement(model, "CAT-QUERY").original_text
    assert "sales_ingestion" in fact_requirement(model, "CAT-LOADER").original_text
    assert all(
        pin.sha256 == sha256(SOURCE.read_bytes()).hexdigest()
        for requirement in model.requirements
        for pin in requirement.evidence
    )


def test_unrelated_existing_architecture_is_not_replaced() -> None:
    imported: ArchitectureModel = imported_model()
    unrelated: ArchitectureModel = replace(
        imported,
        decisions=(
            Decision(
                demo_id("unrelated"),
                "Existing decision",
                "Alternative",
                Provenance("manual", "Architect"),
            ),
        ),
    )
    with pytest.raises(RuntimeError, match="existing architecture catalogue"):
        build_demo_model(unrelated, TASK_ID)


@pytest.mark.anyio
async def test_second_prepare_after_a_decision_reads_same_chat_draft_and_sources_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    model: ArchitectureModel = build_demo_model(imported_model(), TASK_ID)
    accepted: Decision = Decision(
        demo_id("later-decision"),
        "Accepted later change",
        "Alternative",
        Provenance("ai", "Model"),
        status=DecisionStatus.ACCEPTED,
    )
    model = replace(model, decisions=(*model.decisions, accepted))
    draft: DraftView = draft_view(model)
    chat: ChatView = ChatView(id=demo_id("chat"), task_id=TASK_ID, title=DEMO_TITLE, created_at=NOW)
    binding: TaskBinding = TaskBinding(
        TASK_ID,
        demo_id("project"),
        WORKSPACE,
        demo_id("repository"),
        f"refs/heads/task/{TASK_ID}",
        "a" * 40,
        "b" * 40,
        TaskGitState.READY,
    )
    status: TaskArchitectureStatus = TaskArchitectureStatus(
        binding, "b" * 40, 2, "b" * 40, 9, "b" * 40, ()
    )
    requests: list[tuple[str, str]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        assert request.method == "GET"
        if request.url.path == "/api/chats":
            return httpx.Response(200, json=[chat.model_dump(mode="json")])
        if request.url.path == TASK_ROOT + "/architecture-draft":
            return httpx.Response(200, json=draft.model_dump(mode="json"))
        assert request.url.path == TASK_ROOT + "/architecture"
        return httpx.Response(
            200, json=TypeAdapter(TaskArchitectureStatus).dump_python(status, mode="json")
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handle), base_url="http://demo"
    ) as client:
        first: DemoReport = await prepare(client)
        second: DemoReport = await prepare(client)
    assert first == second
    assert first.reused
    assert first.draft.version == 9
    assert first.draft.model is not None
    assert accepted in first.draft.model.decisions
    assert len(requests) == 6
    print_report(second, "http://localhost:3000")
    assert f"http://localhost:3000/chats/{chat.id}" in capsys.readouterr().out
