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
    RequirementsInventory,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ClassifiedInventory,
    ExtractiveInventory,
)
from solution_architect_ai.application.internal.validation.extraction_inventory import (
    validate_primary_inventory,
)
from solution_architect_ai.application.internal.validation.extractive_inventory import (
    bind_inventory,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


class RequirementsExtractionAgent:
    def __init__(self, structured_output_generator: StructuredOutputGenerator) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator

    async def extract(self, request: AgentRequest, budget: ExecutionBudget) -> AgentResult:
        if request.part.extraction_contract_version == "requirements-8":
            return await self.classify(request, budget)
        if request.part.extraction_contract_version in {
            "requirements-5",
            "requirements-6",
            "requirements-7",
        }:
            return await self.extract_selection(request, budget)
        schema: type[RequirementsExtraction] = (
            RequirementsInventory
            if request.part.extraction_contract_version == "requirements-4"
            else RequirementsExtraction
        )

        def validate(payload: RequirementsExtraction) -> None:
            validate_context_language(payload, request.part)
            if isinstance(payload, RequirementsInventory):
                validate_primary_inventory(payload, request.part)

        result: RequirementsExtraction = await self.structured_output_generator.generate(
            StructuredRequest(request.part.messages, request.profile),
            schema,
            budget,
            validator=validate,
        )
        return AgentResult(request.run_id, request.attempt_id, result)

    async def classify(self, request: AgentRequest, budget: ExecutionBudget) -> AgentResult:
        result: RequirementsInventory | None = None

        def validate(selection: ClassifiedInventory) -> None:
            nonlocal result
            result = bind_inventory(selection.inventory(), request.part)

        await self.structured_output_generator.generate(
            StructuredRequest(request.part.messages, request.profile),
            ClassifiedInventory,
            budget,
            validator=validate,
        )
        if result is None:
            raise RuntimeError("unvalidated inventory")
        return AgentResult(request.run_id, request.attempt_id, result)

    async def extract_selection(
        self, request: AgentRequest, budget: ExecutionBudget
    ) -> AgentResult:
        strict_metadata: bool = request.part.extraction_contract_version in {
            "requirements-6",
            "requirements-7",
        }
        allow_leading_metadata: bool = request.part.extraction_contract_version == "requirements-7"

        def validate(selection: ExtractiveInventory) -> None:
            bind_inventory(
                selection,
                request.part,
                strict_metadata=strict_metadata,
                allow_leading_metadata=allow_leading_metadata,
            )

        selection: ExtractiveInventory = await self.structured_output_generator.generate(
            StructuredRequest(request.part.messages, request.profile),
            ExtractiveInventory,
            budget,
            validator=validate,
        )
        return AgentResult(
            request.run_id,
            request.attempt_id,
            bind_inventory(
                selection,
                request.part,
                strict_metadata=strict_metadata,
                allow_leading_metadata=allow_leading_metadata,
            ),
        )
