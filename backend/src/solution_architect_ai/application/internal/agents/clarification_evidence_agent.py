from functools import partial

from solution_architect_ai.application.internal.context.clarifications.clarification_decision_selector import (
    applicable_review_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ContextSource,
    DecisionHistoryContext,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
    SourceReviewSubject,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.revisions import source_review_revision
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    map_review_selection,
    validate_source_review,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    QuestionReviewSelection,
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.messages import MessageRole


class ClarificationEvidenceAgent:
    def __init__(self, structured_output_generator: StructuredOutputGenerator) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator

    @staticmethod
    def schema(
        context: ClarificationContext,
    ) -> type[SourceReviewVerdict | QuestionReviewSelection]:
        version: str | None = (
            context.pipeline_versions.clarification_review_prompt_version
            if context.pipeline_versions
            else None
        )
        return (
            QuestionReviewSelection
            if source_review_revision(version).version == "clarify-review-10"
            else SourceReviewVerdict
        )

    def request(
        self, question: ClarificationQuestion, context: ClarificationContext
    ) -> StructuredRequest:
        aliases: dict[str, str] = {
            identifier: alias for alias, identifier in context.source_aliases.items()
        }
        fragments: list[ContextSource] = (
            [
                ContextSource(fragment_id=alias, text=fragment.text)
                for alias, fragment in review_source_bindings(context).items()
            ]
            if self.schema(context) is QuestionReviewSelection
            else [
                ContextSource(fragment_id=aliases[str(fragment.fragment_id)], text=fragment.text)
                for fragment in context.part.fragments
            ]
        )
        payload: SourceReviewPayload = SourceReviewPayload(
            question=SourceReviewSubject(
                text=question.text,
                basis=question.basis,
                dependent_decision=question.dependent_decision,
                mandatory_conflict=question.mandatory_conflict,
            ),
            fragments=fragments,
            history=context.payload.history,
            decisions=[
                DecisionHistoryContext.from_decision(decision)
                for decision in applicable_review_decisions(context, question)
            ],
        )
        return StructuredRequest(
            (
                StructuredMessage(
                    MessageRole.SYSTEM,
                    source_review_revision(
                        context.pipeline_versions.clarification_review_prompt_version
                        if context.pipeline_versions
                        else None
                    ).text,
                ),
                StructuredMessage(MessageRole.USER, payload.model_dump_json()),
            ),
            context.profile,
        )

    async def review(
        self,
        question: ClarificationQuestion,
        context: ClarificationContext,
        budget: ExecutionBudget,
    ) -> SourceReviewVerdict:
        if self.schema(context) is QuestionReviewSelection:

            def validate(selection: QuestionReviewSelection) -> None:
                validate_source_review(map_review_selection(selection, context), context, question)

            selection: QuestionReviewSelection = await self.structured_output_generator.generate(
                self.request(question, context),
                QuestionReviewSelection,
                budget,
                validator=validate,
            )
            return map_review_selection(selection, context)
        return await self.structured_output_generator.generate(
            self.request(question, context),
            SourceReviewVerdict,
            budget,
            validator=partial(validate_source_review, context=context, question=question),
        )
