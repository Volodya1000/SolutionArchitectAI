from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from solution_architect_ai.application.internal.context.context_models import ContextPart
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.prompts.extraction_prompt import (
    CONTRACT_VERSION,
    PROMPT_VERSION,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile


@dataclass(frozen=True)
class AgentRequest:
    task_id: UUID
    run_id: UUID
    operation_id: UUID
    attempt_id: UUID
    part: ContextPart
    profile: ModelProfile
    contract_version: str = CONTRACT_VERSION
    prompt_version: str = PROMPT_VERSION
    role: Literal["requirements_extraction"] = "requirements_extraction"


@dataclass(frozen=True)
class AgentResult:
    run_id: UUID
    attempt_id: UUID
    payload: RequirementsExtraction
    contract_version: str = CONTRACT_VERSION
    role: Literal["requirements_extraction"] = "requirements_extraction"
