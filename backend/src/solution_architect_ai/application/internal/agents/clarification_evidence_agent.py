from functools import partial

from solution_architect_ai.application.internal.context.clarifications.clarification_decision_selector import (
    applicable_review_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.selected_requirement_evidence import (
    source_aliases_for_pins,
)
from solution_architect_ai.application.internal.context.clarifications.source_payload import (
    review_prompt_fragments,
    source_review_payload_json,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ContextSource,
    DecisionHistoryContext,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewComponent,
    SourceReviewPayload,
    SourceReviewSubject,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    AuthorityDecisionReassessmentSelection,
    AuthorityDecisionReviewSelection,
    DecisionChecks,
    DecisionReassessmentSelection,
    DecisionReviewSelection,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.revisions import (
    ReviewInput,
    ReviewOutput,
    review_contract,
)
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    map_review_selection,
    validate_source_review,
)
from solution_architect_ai.application.internal.validation.decision_checks import bind_checks
from solution_architect_ai.application.internal.validation.decision_review import (
    bind_decision_reassessment,
    bind_decision_review,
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
    ) -> type[
        SourceReviewVerdict
        | QuestionReviewSelection
        | DecisionChecks
        | DecisionReviewSelection
        | DecisionReassessmentSelection
    ]:
        output: ReviewOutput = review_contract(context.pipeline_versions).output
        if output == ReviewOutput.CHECKS:
            return DecisionChecks
        if output == ReviewOutput.AUTHORITY:
            return (
                AuthorityDecisionReassessmentSelection
                if context.review_components
                else AuthorityDecisionReviewSelection
            )
        if output == ReviewOutput.FROZEN and context.review_components:
            return DecisionReassessmentSelection
        if output in {ReviewOutput.DECISION, ReviewOutput.FROZEN}:
            return DecisionReviewSelection
        return QuestionReviewSelection if output == ReviewOutput.QUESTION else SourceReviewVerdict

    def request(
        self, question: ClarificationQuestion, context: ClarificationContext
    ) -> StructuredRequest:
        compact: bool = review_contract(context.pipeline_versions).compact
        dense: bool = review_contract(context.pipeline_versions).inputs == ReviewInput.DENSE
        fragments: list[ContextSource] = review_prompt_fragments(
            context,
            selectable=issubclass(
                self.schema(context),
                (
                    QuestionReviewSelection,
                    DecisionReviewSelection,
                    DecisionReassessmentSelection,
                    DecisionChecks,
                ),
            ),
            locations=issubclass(
                self.schema(context),
                (DecisionReviewSelection, DecisionReassessmentSelection, DecisionChecks),
            ),
            dense=dense,
        )
        payload: SourceReviewPayload = SourceReviewPayload(
            question=SourceReviewSubject(
                text=question.text,
                basis=question.basis,
                dependent_decision=question.dependent_decision,
                mandatory_conflict=("confirmed" if question.mandatory_conflict else None)
                if compact
                else question.mandatory_conflict,
                subject_fragment_ids=source_aliases_for_pins(
                    question.sources, context.part.fragments, review_source_bindings(context)
                )
                if review_contract(context.pipeline_versions).subject
                else [],
            ),
            fragments=fragments,
            history=[
                item
                for item in context.payload.history
                if not (compact and item.id == question.id and item.revision == question.revision)
            ],
            decisions=[
                DecisionHistoryContext.from_decision(decision)
                for decision in applicable_review_decisions(context, question)
            ],
            components=[
                SourceReviewComponent(
                    component_index=item.component_index,
                    text=item.question.text,
                    basis=item.question.basis,
                    dependent_decision=item.question.dependent_decision,
                    mandatory_conflict=item.question.mandatory_conflict,
                    subject_fragment_ids=source_aliases_for_pins(
                        item.question.sources,
                        context.part.fragments,
                        review_source_bindings(context),
                    )
                    if compact
                    else [],
                )
                for item in context.review_components
            ],
        )
        return StructuredRequest(
            (
                StructuredMessage(
                    MessageRole.SYSTEM,
                    review_contract(context.pipeline_versions).text,
                ),
                StructuredMessage(
                    MessageRole.USER,
                    source_review_payload_json(
                        payload,
                        compact=compact,
                        include_choice=review_contract(context.pipeline_versions).include_choice,
                        dense=dense,
                        selections=issubclass(
                            self.schema(context),
                            (
                                DecisionReviewSelection,
                                DecisionReassessmentSelection,
                                DecisionChecks,
                            ),
                        ),
                    ),
                ),
            ),
            context.profile,
            renderer=context.part.renderer,
        )

    async def review(
        self,
        question: ClarificationQuestion,
        context: ClarificationContext,
        budget: ExecutionBudget,
    ) -> SourceReviewVerdict:
        if self.schema(context) is DecisionChecks:

            def validate_checks(selection: DecisionChecks) -> None:
                bind_checks(selection, context, question)

            checks: DecisionChecks = await self.structured_output_generator.generate(
                self.request(question, context), DecisionChecks, budget, validator=validate_checks
            )
            return bind_checks(checks, context, question)
        if issubclass(self.schema(context), DecisionReassessmentSelection):
            reassessment_schema: type[DecisionReassessmentSelection] = (
                AuthorityDecisionReassessmentSelection
                if self.schema(context) is AuthorityDecisionReassessmentSelection
                else DecisionReassessmentSelection
            )

            def validate_reassessment(selection: DecisionReassessmentSelection) -> None:
                bind_decision_reassessment(selection, context, question)

            reassessed: DecisionReassessmentSelection = (
                await self.structured_output_generator.generate(
                    self.request(question, context),
                    reassessment_schema,
                    budget,
                    validator=validate_reassessment,
                )
            )
            return bind_decision_reassessment(reassessed, context, question)
        if issubclass(self.schema(context), DecisionReviewSelection):
            assessment_schema: type[DecisionReviewSelection] = (
                AuthorityDecisionReviewSelection
                if self.schema(context) is AuthorityDecisionReviewSelection
                else DecisionReviewSelection
            )

            def validate_decisions(selection: DecisionReviewSelection) -> None:
                bind_decision_review(selection, context, question)

            assessed: DecisionReviewSelection = await self.structured_output_generator.generate(
                self.request(question, context),
                assessment_schema,
                budget,
                validator=validate_decisions,
            )
            return bind_decision_review(assessed, context, question)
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
