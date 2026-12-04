from functools import partial

from solution_architect_ai.application.internal.architecture.design_decisions import (
    decision_question,
)
from solution_architect_ai.application.internal.architecture.design_rules import preflight_question
from solution_architect_ai.application.internal.architecture.design_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.design_prompt import design_messages
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


class ArchitectureDesignAgent:
    def __init__(self, structured_output_generator: StructuredOutputGenerator) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator

    async def design(
        self,
        context: DesignContext,
        profile: ModelProfile,
        budget: ExecutionBudget,
    ) -> DesignResponse:
        budget.check()
        question: DesignResponse | None = decision_question(context) or preflight_question(context)
        if question is not None:
            return question
        return await self.structured_output_generator.generate(
            StructuredRequest(
                design_messages(context),
                profile,
                correction_guidance="Preserve all other correct fields and their types. Return the corrected full object.",
                retain_last_response=True,
            ),
            DesignResponse,
            budget,
            validator=partial(validate_design, context=context),
        )
