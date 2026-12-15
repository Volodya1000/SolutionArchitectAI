"""Freeze the initial design request for audit independently of future code versions.

The caller supplies an already safe profile configuration, without credentials.
This records the initial rendered messages and native schema separately; it does
not call a model, capture reasoning, or invent later retries or usage metrics.
"""

from typing import Final

from pydantic import BaseModel, JsonValue

from solution_architect_ai.application.internal.architecture.design.design_profile import (
    design_profile,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import DialogueContext
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
    canonical_json,
    digest_text,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentDesignResponse,
    DataDesignResponse,
    InteractionDesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignResponse,
)
from solution_architect_ai.application.internal.prompts.correction import (
    CORRECTION_HASH,
    DESIGN_GUIDANCE,
    DIALOGUE_GUIDANCE,
    INITIAL_GUIDANCE,
)
from solution_architect_ai.application.internal.prompts.design_prompt import (
    CONTRACT_VERSION,
    PROMPT_VERSION,
    design_messages,
)
from solution_architect_ai.application.internal.prompts.dialogue_prompt import (
    DIALOGUE_VERSION,
    dialogue_messages,
    dialogue_schema,
)
from solution_architect_ai.application.internal.prompts.first_design_prompt import (
    FIRST_PROMPT_VERSION,
    first_messages,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    PROMPT_VERSION as STRUCTURED_PROMPT_VERSION,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import render_messages
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)

SNAPSHOT_VERSION: Final[str] = "proposal-generation-snapshot-1"


def generation_snapshot(
    context: DesignContext | FirstDesignContext, profile: ModelProfile, profile_json: str
) -> str:
    if isinstance(context, DesignContext):
        profile = design_profile(context, profile)
    model_profile: dict[str, JsonValue] = {
        "name": profile.name,
        "mode": profile.mode.value,
        "context_window": profile.context_window,
        "output_limit": profile.output_limit,
        "service_tokens": profile.service_tokens,
    }
    profile_payload: dict[str, JsonValue] = {
        "model_profile": model_profile,
        "profile_json": profile_json,
    }
    schema: type[BaseModel]
    inputs: tuple[StructuredMessage, ...]
    prompt: str
    contract: str
    if isinstance(context, DialogueContext):
        schema, inputs = dialogue_schema(context.command.intent), dialogue_messages(context)
        prompt, contract = DIALOGUE_VERSION, "architecture-dialogue/v3"
    elif isinstance(context, FirstDesignContext):
        schema, inputs = FirstDesignResponse, first_messages(context)
        prompt, contract = FIRST_PROMPT_VERSION, "initial-design/v1"
    else:
        schema = {"interactions": InteractionDesignResponse, "data_flows": DataDesignResponse}.get(
            context.design_scope, ComponentDesignResponse
        )
        inputs = design_messages(context)
        prompt, contract = PROMPT_VERSION, CONTRACT_VERSION
    messages: tuple[StructuredMessage, ...] = render_messages(
        StructuredRequest(inputs, profile), schema
    )
    snapshot: dict[str, JsonValue] = {
        "version": SNAPSHOT_VERSION,
        "prompt_version": prompt,
        "prompt_hash": digest_text(inputs[0].content),
        "rendered_system_hash": digest_text(messages[0].content),
        "output_contract": schema.__name__,
        "correction_hash": CORRECTION_HASH,
        "correction_guidance": DIALOGUE_GUIDANCE
        if isinstance(context, DialogueContext)
        else INITIAL_GUIDANCE
        if isinstance(context, FirstDesignContext)
        else DESIGN_GUIDANCE,
        "input_limit": profile.input_limit,
        "shared_context": profile.shared_context,
        "contract_version": contract,
        "structured_prompt_version": STRUCTURED_PROMPT_VERSION,
        "input_digest": context.input_digest,
        "mode": profile.mode.value,
        **profile_payload,
        "profile_digest": digest_text(canonical_json(profile_payload)),
        "response_schema": JSON_ADAPTER.validate_python(schema.model_json_schema()),
        "messages": [
            {"role": message.role.value, "content": message.content} for message in messages
        ],
    }
    snapshot["snapshot_digest"] = digest_text(canonical_json(snapshot))
    return canonical_json(snapshot)
