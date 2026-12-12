import json
from hashlib import sha256
from ipaddress import ip_address
from typing import Literal
from urllib.parse import SplitResult, urlsplit

from solution_architect_ai.application.models.inbound.model_connection import ModelConnection
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.config.models import LLMSettings


def generation_profile(settings: LLMSettings, *, output_limit: int | None = None) -> ModelProfile:
    return ModelProfile(
        settings.model,
        StructuredMode(settings.structured_mode),
        settings.context_window,
        settings.output_limit if output_limit is None else output_limit,
        settings.service_tokens,
        settings.input_limit,
        settings.shared_context,
    )


def connection_info(settings: LLMSettings) -> ModelConnection:
    endpoint: SplitResult = urlsplit(settings.base_url)
    host: str = endpoint.hostname or ""
    mode: Literal["local", "external", "fake"] = "external"
    if host == "fake-llm":
        mode = "fake"
    elif host in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "vllm"}:
        mode = "local"
    else:
        try:
            if ip_address(host).is_private:
                mode = "local"
        except ValueError:
            pass
    mode = settings.connection_mode or mode
    profile_json: str = json.dumps(
        {**settings.model_dump(mode="json", exclude={"api_key"}), "connection_mode": mode},
        sort_keys=True,
    )
    return ModelConnection(
        config_digest=sha256(profile_json.encode()).hexdigest(),
        model=settings.model,
        endpoint=settings.base_url,
        mode=mode,
        structured_mode=StructuredMode(settings.structured_mode),
        output_limit=settings.output_limit,
    )
