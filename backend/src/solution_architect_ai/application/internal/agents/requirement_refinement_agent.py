from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementCandidate,
    RefinementInput,
)
from solution_architect_ai.application.internal.prompts.requirement_refinement_prompt import (
    INSTRUCTIONS,
)
from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    review_language,
)
from solution_architect_ai.application.internal.validation.requirement_refinement_validation import (
    validate_refinement_support,
)
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementContent,
)


class RequirementRefinementAgent:
    def __init__(self, generation: ReviewGeneration) -> None:
        self.generation: ReviewGeneration = generation

    async def prepare(self, context: RefinementInput) -> RefinementContent:
        candidate: RefinementCandidate = await self.generation.generate(
            INSTRUCTIONS + review_language(context.messages),
            context.model_dump_json(),
            RefinementCandidate,
        )
        return validate_refinement_support(candidate, context.messages)
