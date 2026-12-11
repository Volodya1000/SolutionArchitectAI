"""Operation output ceilings preserve input room without enlarging model capacity."""

from dataclasses import replace
from typing import Final

from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile

DATA_OUTPUT_LIMIT: Final[int] = 3072


def design_profile(context: DesignContext, profile: ModelProfile) -> ModelProfile:
    if context.design_scope != "component_responsibility":
        return replace(profile, output_limit=min(profile.output_limit, DATA_OUTPUT_LIMIT))
    return profile
