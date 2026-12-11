import json
from dataclasses import replace
from time import monotonic
from typing import Final
from uuid import UUID, uuid5

import httpx
import pytest
from langchain_openai import ChatOpenAI

from backend.test_helpers.model_http_clients import model_http_clients
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.design.design_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance, SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    TaskArchitectureScope,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.fake_llm.design import code_mentioned
from tools.fake_llm.server import configured_port, structured_answer

NAMESPACE: Final[UUID] = UUID("548d3d57-d0f0-4786-89be-420f467c97b9")


def identifier(name: str) -> UUID:
    return uuid5(NAMESPACE, name)


def context_fixture() -> DesignContext:
    owner: ArchitectureObject = ArchitectureObject(
        identifier("owner"), "Internal system", ObjectKind.SYSTEM, Provenance("manual", "architect")
    )
    component: ArchitectureObject = ArchitectureObject(
        identifier("component"),
        "Opaque asset",
        ObjectKind.COMPONENT,
        Provenance("manual", "architect"),
        owner_id=owner.id,
        attributes=(
            Attribute("responsibility", "Load sales daily."),
            Attribute("role", "ingestion"),
        ),
    )
    requirement: Requirement = Requirement(
        identifier("requirement"),
        2,
        "ANY-CODE",
        RequirementCategory.FUNCTIONAL,
        "Load sales daily.",
        "Load sales daily.",
        "needs_review",
    )
    folder: ViewFolder = ViewFolder(identifier("folder"), "Logical")
    view: View = View(identifier("view"), "Reporting", folder.id, "logical")
    model: ArchitectureModel = ArchitectureModel(
        NAMESPACE,
        "Synthetic",
        objects=(owner, component),
        requirements=(requirement,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
        scope=TaskArchitectureScope(
            identifier("task"),
            "Task",
            context=(Attribute(f"responsibility_role:{requirement.id}", "ingestion"),),
        ),
    )
    return build_context(
        model, EntityRevision(requirement.id, 2), view.id, "Assign responsibility."
    )


def fake_response(context: DesignContext) -> DesignResponse:
    body: dict[str, object] = {
        "messages": [
            {"role": "system", "content": "Architecture design prompt architecture-design-1"},
            {"role": "user", "content": context.manifest_json},
        ],
        "stream": False,
    }
    response: DesignResponse = DesignResponse.model_validate_json(structured_answer(body))
    validate_design(response, context)
    return response


def test_fake_uses_exact_fact_alias_for_reuse_independently_of_component_name() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = fake_response(context)
    assert isinstance(response.result, DesignProposal)
    assert isinstance(response.result.choice, ReuseComponent)
    component_alias: str = next(
        item.alias for item in context.aliases if item.ref.id == identifier("component")
    )
    assert response.result.choice.existing_ref == component_alias
    assert any(
        item.ref == component_alias and item.quote == "Load sales daily."
        for item in response.result.rationale.evidence
    )


def test_fake_creates_when_complete_catalog_has_no_components_and_one_internal_owner() -> None:
    context: DesignContext = context_fixture()
    model: ArchitectureModel = replace(context.model, objects=(context.model.objects[0],))
    context = build_context(model, context.requirement_ref, context.view_id, context.request_text)
    response: DesignResponse = fake_response(context)
    assert isinstance(response.result, DesignProposal)
    assert isinstance(response.result.choice, CreateInternalComponent)
    assert not response.result.considered_candidates
    owner_alias: str = next(
        item.alias for item in context.aliases if item.ref.id == identifier("owner")
    )
    assert response.result.choice.owner_ref == owner_alias


def test_fake_returns_question_when_only_component_name_suggests_responsibility() -> None:
    context: DesignContext = context_fixture()
    model: ArchitectureModel = replace(
        context.model,
        objects=tuple(
            replace(item, name="Load sales daily.", attributes=())
            if item.kind == ObjectKind.COMPONENT
            else item
            for item in context.model.objects
        ),
    )
    context = build_context(model, context.requirement_ref, context.view_id, context.request_text)
    assert isinstance(fake_response(context).result, DesignNeedsInput)


def test_fake_keeps_extraction_route_for_non_design_requests() -> None:
    response: object = json.loads(
        structured_answer({"messages": [{"role": "user", "content": '{"fragments": []}'}]})
    )
    assert response == {"requirements": [], "gaps": [], "contradictions": []}


def test_fake_port_override_preserves_default_and_supports_task_local_runtime() -> None:
    assert configured_port() == 8000
    assert configured_port("9011") == 9011


def source_pin(name: str, quote: str) -> SourcePin:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    document_id: UUID = identifier(f"document-{name}")
    version_id: UUID = identifier(f"version-{name}")
    fragment_id: UUID = identifier(f"fragment-{name}")
    return SourcePin(
        evidence_identity(document_id, version_id, "a" * 64, fragment_id, locator, quote),
        document_id,
        version_id,
        "a" * 64,
        fragment_id=fragment_id,
        locator=locator,
        quote=quote,
        parser_version="synthetic-1",
        parse_digest="b" * 64,
        evidence_status=EvidenceStatus.VERIFIED,
    )


def test_fake_cites_bound_rules_and_explicit_related_code_without_borrowing_other_evidence() -> (
    None
):
    context: DesignContext = context_fixture()
    selected_pin: SourcePin = source_pin(
        "selected", "Source states a timing goal and an exception."
    )
    related_pin: SourcePin = source_pin(
        "related", "Upstream delays move the start of the timing goal."
    )
    rule_pin: SourcePin = source_pin("rule", "Do not combine loading and query execution.")
    selected: Requirement = replace(
        context.model.requirements[0],
        original_text="Load sales daily. Timing exception LIMIT-70 applies.",
        evidence=(selected_pin,),
    )
    related: Requirement = replace(
        selected,
        id=identifier("related"),
        code="LIMIT-70",
        revision=7,
        original_text="Upstream delays move the start of the timing goal.",
        normalized_text="Upstream delays move the start of the timing goal.",
        evidence=(related_pin,),
    )
    collision: Requirement = replace(
        related,
        id=identifier("collision"),
        code="LIMIT-7",
        original_text="CSV files use UTF-8.",
        normalized_text="CSV files use UTF-8.",
        evidence=(),
    )
    unrelated: Requirement = replace(
        collision,
        id=identifier("csv"),
        code="CSV-2",
        original_text="Allow CSV exports.",
        normalized_text="Allow CSV exports.",
    )
    rule: ArchitectureRule = ArchitectureRule(
        identifier("rule"),
        4,
        "SEP-9",
        "Ingestion must be separate from query serving.",
        "Separate roles.",
        True,
        evidence=(rule_pin,),
        formalization=RuleFormalization(
            expression="ingestion|query", validator_id="component-responsibility-separation/v1"
        ),
    )
    model: ArchitectureModel = replace(
        context.model,
        requirements=(selected, unrelated, collision, related),
        rules=(rule,),
        sources=(selected_pin, related_pin, rule_pin),
    )
    context = build_context(model, context.requirement_ref, context.view_id, context.request_text)
    response: DesignResponse = fake_response(context)
    assert isinstance(response.result, DesignProposal)
    cited: dict[UUID, str] = {
        binding.ref.id: citation.quote
        for citation in response.result.rationale.evidence
        for binding in context.aliases
        if binding.alias == citation.ref
    }
    assert cited[related.id] == related.original_text
    assert cited[rule.id] == rule.text
    assert collision.id not in cited
    assert unrelated.id not in cited
    rule_binding: DesignAlias = next(
        item
        for item in context.aliases
        if item.ref.kind == SubjectKind.RULE and item.ref.id == rule.id
    )
    assert rule_binding.pins == (rule_pin,)
    assert rule_pin.quote != cited[rule.id]
    assert "query" in response.result.rationale.statement
    assert "Load sales daily." in response.result.rationale.statement
    candidate: DesignPreview = preview(
        context, response, identifier("proposal"), JsonArchitectureCodec()
    )
    # A fake model's code/quote selection does not verify a paraphrased source mapping.
    assert candidate.status == "needs_input"
    assert candidate.candidate is None
    assert {issue.code for issue in candidate.diagnostics} == {"mandatory_support_unverified"}
    assert {issue.entity_id for issue in candidate.diagnostics} == {selected.id, rule.id}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("LIMIT-70", True),
        ("(LIMIT-70)", True),
        ("LIMIT-700", False),
        ("LIMIT-70-extra", False),
        ("XLIMIT-70", False),
        ("LIMIT-70_suffix", False),
    ],
)
def test_referenced_codes_match_complete_identifiers(text: str, expected: bool) -> None:
    assert code_mentioned(text, "LIMIT-70") is expected


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(item.content) for item in messages)


@pytest.mark.anyio
@pytest.mark.parametrize("mode", list(StructuredMode))
async def test_fake_design_crosses_sdk_schema_decoder_and_common_generator(
    mode: StructuredMode,
) -> None:
    received: list[dict[str, object]] = []

    def respond(incoming: httpx.Request) -> httpx.Response:
        body: dict[str, object] = json.loads(incoming.content)
        received.append(body)
        return httpx.Response(
            200,
            json={
                "id": "fake-design",
                "object": "chat.completion",
                "created": 1,
                "model": "fake-chat",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": structured_answer(body)},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    async with model_http_clients(respond) as clients:
        model: ChatOpenAI = ChatOpenAI(
            model="fake-chat",
            api_key="local-test",
            base_url="http://local.test/v1",
            http_async_client=clients.asynchronous,
            http_client=clients.synchronous,
            max_retries=0,
            streaming=False,
            stream_usage=False,
            http_socket_options=(),
        )
        agent: ArchitectureDesignAgent = ArchitectureDesignAgent(
            StructuredOutputGenerator(
                LangChainStructuredModel(model),
                GenerationPolicy(1, 60, 6, 8, 0, 3500, backoff_max=0, jitter=0),
                CharacterCounter(),
                TenacityRetryExecutor(),
                AsyncioTechnicalExecution(),
                PydanticResponseDecoder(),
            )
        )
        execution: ExecutionBudget = ExecutionBudget(
            max_total_requests=1,
            deadline=monotonic() + 10,
            request_timeout=5,
            network_retries=0,
            correction_retries=0,
        )
        response: DesignResponse = await agent.design(
            context_fixture(), ModelProfile("fake-chat", mode, 50000, 5000), execution
        )
    assert isinstance(response.result, DesignProposal)
    assert isinstance(response.result.choice, ReuseComponent)
    assert execution.requests == 1
    assert len(received) == 1
    assert "tools" not in received[0]
    if mode == StructuredMode.NATIVE_JSON_SCHEMA:
        response_format: object = received[0]["response_format"]
        assert isinstance(response_format, dict)
        assert response_format["type"] == "json_schema"
