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
