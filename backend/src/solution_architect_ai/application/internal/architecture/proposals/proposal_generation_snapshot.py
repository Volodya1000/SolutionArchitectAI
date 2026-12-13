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
from solution_architect_ai.application.internal.prompts.design_prompt import (
    CONTRACT_VERSION,
    PROMPT_VERSION,
    design_messages,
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
    schema: type[BaseModel] = (
        FirstDesignResponse
        if isinstance(context, FirstDesignContext)
        else InteractionDesignResponse
        if context.design_scope == "interactions"
        else DataDesignResponse
        if context.design_scope == "data_flows"
        else ComponentDesignResponse
    )
    messages: tuple[StructuredMessage, ...] = render_messages(
        StructuredRequest(
            first_messages(context)
            if isinstance(context, FirstDesignContext)
            else design_messages(context),
            profile,
        ),
        schema,
    )
    snapshot: dict[str, JsonValue] = {
        "version": SNAPSHOT_VERSION,
        "prompt_version": FIRST_PROMPT_VERSION
        if isinstance(context, FirstDesignContext)
        else PROMPT_VERSION,
        "contract_version": "initial-design/v1"
        if isinstance(context, FirstDesignContext)
        else CONTRACT_VERSION,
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
