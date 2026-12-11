from functools import partial

from solution_architect_ai.application.internal.architecture.design_decisions import (
    decision_question,
)
from solution_architect_ai.application.internal.architecture.design_profile import design_profile
from solution_architect_ai.application.internal.architecture.design_rules import preflight_question
from solution_architect_ai.application.internal.architecture.design_validation import (
    validate_component_response,
    validate_data_response,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentDesignResponse,
    DataDesignResponse,
    DesignResponse,
)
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
        question: DesignResponse | None = (
            decision_question(context) or preflight_question(context)
            if context.design_scope == "component_responsibility"
            else None
        )
        if question is not None:
            return question
        request: StructuredRequest = StructuredRequest(
            design_messages(context),
            design_profile(context, profile),
            correction_guidance="Preserve all other correct fields and their types. Return the corrected full object.",
            retain_last_response=True,
        )
        if context.design_scope == "data_flows":
            data_response: DataDesignResponse = await self.structured_output_generator.generate(
                request,
                DataDesignResponse,
                budget,
                validator=partial(validate_data_response, context=context),
            )
            return DesignResponse(result=data_response.result)
        component_response: ComponentDesignResponse = (
            await self.structured_output_generator.generate(
                request,
                ComponentDesignResponse,
                budget,
                validator=partial(validate_component_response, context=context),
            )
        )
        return DesignResponse(result=component_response.result)
