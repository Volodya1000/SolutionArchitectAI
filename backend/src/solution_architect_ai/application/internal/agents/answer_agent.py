from solution_architect_ai.application.internal.context.discussion.review_input import review_input
from solution_architect_ai.application.internal.models.answer_review_models import AnswerCandidate
from solution_architect_ai.application.internal.prompts.answer_review_prompt import INSTRUCTIONS
from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    review_language,
)
from solution_architect_ai.application.internal.validation.answer_review_validation import (
    validate_answer,
)
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext


class AnswerAgent:
    def __init__(self, generation: ReviewGeneration) -> None:
        self.generation: ReviewGeneration = generation

    @property
    def model_name(self) -> str:
        return self.generation.model_name

    async def prepare(self, context: ReviewContext) -> AnswerCandidate:
        candidate: AnswerCandidate = await self.generation.generate(
            INSTRUCTIONS + review_language(context.messages),
            review_input(context, "answer").model_dump_json(),
            AnswerCandidate,
        )
        return validate_answer(candidate, context)
