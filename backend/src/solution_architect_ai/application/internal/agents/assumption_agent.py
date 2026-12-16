from solution_architect_ai.application.internal.context.discussion.review_input import review_input
from solution_architect_ai.application.internal.models.answer_review_models import (
    AssumptionCandidate,
    AssumptionDraft,
)
from solution_architect_ai.application.internal.prompts.assumption_review_prompt import (
    assumption_instructions,
)
from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    review_language,
)
from solution_architect_ai.application.internal.validation.answer_review_validation import (
    validate_assumption,
)
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.models.inbound.answer_review import PrepareAssumption
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext


class AssumptionAgent:
    def __init__(self, generation: ReviewGeneration) -> None:
        self.generation: ReviewGeneration = generation

    @property
    def model_name(self) -> str:
        return self.generation.model_name

    async def prepare(
        self, context: ReviewContext, command: PrepareAssumption
    ) -> AssumptionCandidate:
        draft: AssumptionDraft = await self.generation.generate(
            assumption_instructions(command.purpose) + review_language(context.messages),
            review_input(context, command.purpose).model_dump_json(),
            AssumptionDraft,
        )
        return validate_assumption(draft.candidate, context, command)
