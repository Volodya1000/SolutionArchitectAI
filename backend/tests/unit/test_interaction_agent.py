from time import monotonic

import pytest
from pydantic import BaseModel, JsonValue, TypeAdapter

from backend.test_helpers.data_flows import alias
from backend.test_helpers.interaction_wire import restored_text
from backend.test_helpers.interactions import corporate_interaction_model, interaction_record
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_profile import (
    design_profile,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    focus_interaction_subject,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_revision import (
    attach_previous_proposal,
    previous_proposal,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignNeedsInput,
    DesignResponse,
    InteractionDesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.design_prompt import design_messages
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    render_messages,
    token_messages,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Relationship,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


class CapturingInteractionModel:
    def __init__(self) -> None:
        self.requests: list[StructuredRequest] = []
        self.schemas: list[type[BaseModel]] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        self.schemas.append(schema)
        response: DesignResponse = DesignResponse(
            result=DesignNeedsInput(
                tag="needs_input",
                question="Подтвердите правило транспорта.",
                gap="Требуется проверка применимости.",
                dependent_decision="Изменение интерфейса.",
                available_evidence=(),
            )
        )
        return StructuredResponse(text=response.model_dump_json(), finish_reason="stop")


@pytest.mark.anyio
async def test_create_edit_and_revision_admit_actual_scoped_schema_with_corporate_catalog() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    initial: DesignContext
    record, base, initial, _ = interaction_record()
    accepted: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    call: Relationship = next(item for item in accepted.relationships if item.kind == "interaction")
    model: ArchitectureModel = corporate_interaction_model(accepted)
    initial = build_context(
        corporate_interaction_model(base.model),
        initial.requirement_ref,
        initial.view_id,
        initial.request_text,
        design_scope="interactions",
    )
    assert len(model.rules) == 11
    assert sum(len(rule.text.splitlines()) for rule in model.rules) == 35
    selected: DesignContext = focus_interaction_subject(
        build_context(
            model,
            initial.requirement_ref,
            initial.view_id,
            "Change only the interface to HTTPS/8443.",
            design_scope="interactions",
        ),
        call.semantics.interface_id,
    )
    revised: DesignContext = attach_previous_proposal(
        selected,
        previous_proposal(
            record, selected, "Use HTTPS/8443 and keep the response and independent sales flow."
        ),
    )
    scripted: CapturingInteractionModel = CapturingInteractionModel()
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        scripted,
        GenerationPolicy(1, 60, 6, 8, 0, 3500, backoff_max=0, jitter=0),
        LangChainTokenCounter(2),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    profile: ModelProfile = ModelProfile(
        "configured-default", StructuredMode.NATIVE_JSON_SCHEMA, 12288, 6912, 256
    )
    for context in (initial, selected, revised):
        budget: ExecutionBudget = ExecutionBudget(
            1, monotonic() + 10, 5, network_retries=0, correction_retries=0
        )
        estimate: int = LangChainTokenCounter(2).count(
            token_messages(
                render_messages(
                    StructuredRequest(design_messages(context), design_profile(context, profile)),
                    InteractionDesignResponse,
                    include_native_schema=True,
                )
            )
        )
        assert estimate <= 12288 - 3072 - 256, (context.previous_proposal is not None, estimate)
        result: DesignResponse = await ArchitectureDesignAgent(generator).design(
            context, profile, budget
        )
        assert isinstance(result.result, DesignNeedsInput)
        assert budget.requests == 1
        assert_corporate_wire(context)
    assert len(scripted.requests) == 3
    assert scripted.schemas == [InteractionDesignResponse] * 3
    assert all(
        request.profile.context_window == 12288 and request.profile.output_limit == 3072
        for request in scripted.requests
    )
    assert profile.output_limit == 6912
    assert (
        "Authorize every request against the assigned recipient and role." in revised.manifest_json
    )
    assert "Corporate service 12" in revised.manifest_json


@pytest.mark.anyio
async def test_oversized_interaction_context_returns_needs_input_without_model_invocation() -> None:
    context: DesignContext
    _, _, context, _ = interaction_record()
    scripted: CapturingInteractionModel = CapturingInteractionModel()
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        scripted,
        GenerationPolicy(1, 60, 6, 8, 0, 3500, backoff_max=0, jitter=0),
        LangChainTokenCounter(2),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    budget: ExecutionBudget = ExecutionBudget(
        1, monotonic() + 10, 5, network_retries=0, correction_retries=0
    )
    result: DesignResponse = await ArchitectureDesignAgent(generator).design(
        context, ModelProfile("too-small", StructuredMode.NATIVE_JSON_SCHEMA, 512, 128, 64), budget
    )
    assert isinstance(result.result, DesignNeedsInput)
    assert result.result.gap
    assert result.result.dependent_decision
    assert not scripted.requests
    assert budget.requests == 0


def assert_corporate_wire(context: DesignContext) -> None:
    payload: dict[str, JsonValue] = TypeAdapter(dict[str, JsonValue]).validate_json(
        design_messages(context)[-1].content
    )
    aliases: JsonValue = payload["aliases"]
    assert isinstance(aliases, dict)
    for rule in context.model.rules:
        assert restored_text(aliases, alias(context, rule.id)) == rule.text + "\n" + rule.summary
    for source in context.model.sources:
        assert isinstance(source, SourcePin)
        key: str = next(
            item.alias
            for item in context.aliases
            if item.ref.kind == "source" and item.ref.id == source.id
        )
        assert aliases[key] == {"text": source.quote}
