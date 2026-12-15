from functools import partial

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.architecture.applicability.roles import (
    preflight_question,
)
from solution_architect_ai.application.internal.architecture.design.design_decisions import (
    decision_question,
)
from solution_architect_ai.application.internal.architecture.design.design_profile import (
    design_profile,
)
from solution_architect_ai.application.internal.architecture.dialogue.candidate import (
    validate_reply,
)
from solution_architect_ai.application.internal.architecture.dialogue.context import DialogueContext
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    validate_response,
)
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_component_response,
    validate_data_response,
    validate_interaction_response,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    ComponentDesignResponse,
    DataDesignResponse,
    DesignNeedsInput,
    DesignResponse,
    InteractionDesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.dialogue import (
    ChangeResponse,
    DialogueResponse,
    ExplanationResponse,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignResponse,
)
from solution_architect_ai.application.internal.prompts.design_prompt import design_messages
from solution_architect_ai.application.internal.prompts.dialogue_prompt import (
    dialogue_messages,
    dialogue_schema,
)
from solution_architect_ai.application.internal.prompts.first_design_prompt import first_messages
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


class ArchitectureDesignAgent:
    def __init__(self, structured_output_generator: StructuredOutputGenerator) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator

    async def dialogue(
        self, context: DialogueContext, profile: ModelProfile, budget: ExecutionBudget
    ) -> DialogueResponse:
        response: (
            ExplanationResponse | ChangeResponse
        ) = await self.structured_output_generator.generate(
            StructuredRequest(
                dialogue_messages(context),
                profile,
                correction_guidance="Return the complete corrected result. Use exact keys from this snapshot.",
                retain_last_response=True,
            ),
            dialogue_schema(context.command.intent),
            budget,
            validator=partial(validate_reply, context=context),
        )
        return DialogueResponse(result=response.result)

    async def first_design(
        self, context: FirstDesignContext, profile: ModelProfile, budget: ExecutionBudget
    ) -> FirstDesignResponse:
        return await self.structured_output_generator.generate(
            StructuredRequest(
                first_messages(context),
                profile,
                correction_guidance="Return the entire corrected packet. Use participant keys in exchanges. Keep verified decisions in refs. Do not add undocumented capabilities.",
                retain_last_response=True,
            ),
            FirstDesignResponse,
            budget,
            validator=partial(validate_response, context=context),
        )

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
        if context.design_scope == "interactions":
            return await self._design_interactions(context, request, budget)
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

    async def _design_interactions(
        self, context: DesignContext, request: StructuredRequest, budget: ExecutionBudget
    ) -> DesignResponse:
        try:
            interaction_response: InteractionDesignResponse = (
                await self.structured_output_generator.generate(
                    request,
                    InteractionDesignResponse,
                    budget,
                    validator=partial(validate_interaction_response, context=context),
                )
            )
        except StructuredGenerationFailure as error:
            if error.reason != StructuredErrorCode.CONTEXT_TOO_LARGE:
                raise
            return DesignResponse(
                result=DesignNeedsInput(
                    tag="needs_input",
                    question="Выберите подходящий профиль модели или отдельную задачу нужной архитектурной области.",
                    gap="Полный контекст взаимодействий, включая обязательные основания, не помещается в окно выбранной модели; источники не исключены.",
                    dependent_decision="Подготовка изменения интерфейсов и вызовов приостановлена до выбора подходящей области и ёмкости контекста.",
                    available_evidence=(),
                )
            )
        return DesignResponse(result=interaction_response.result)
