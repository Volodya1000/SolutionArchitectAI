from functools import partial

from solution_architect_ai.application.internal.agents.extraction_result_mapper import (
    validate_context_language,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.extraction_agent_models import (
    AgentRequest,
    AgentResult,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


class RequirementsExtractionAgent:
    def __init__(self, structured_output_generator: StructuredOutputGenerator) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator

    async def extract(self, request: AgentRequest, budget: ExecutionBudget) -> AgentResult:
        result: RequirementsExtraction = await self.structured_output_generator.generate(
            StructuredRequest(request.part.messages, request.profile),
            RequirementsExtraction,
            budget,
            validator=partial(validate_context_language, part=request.part),
        )
        return AgentResult(request.run_id, request.attempt_id, result)
