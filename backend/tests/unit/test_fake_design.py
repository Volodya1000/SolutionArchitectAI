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
from solution_architect_ai.application.internal.architecture.design_context import build_context
from solution_architect_ai.application.internal.architecture.design_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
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
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    TaskArchitectureScope,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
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
