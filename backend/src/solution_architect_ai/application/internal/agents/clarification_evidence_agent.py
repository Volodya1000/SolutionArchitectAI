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
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    source_location,
)
from solution_architect_ai.application.internal.context.clarifications.source_payload import (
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
    DecisionReassessmentSelection,
    DecisionReviewSelection,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.revisions import source_review_revision
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    map_review_selection,
    validate_source_review,
)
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
        | DecisionReviewSelection
        | DecisionReassessmentSelection
    ]:
        version: str | None = (
            context.pipeline_versions.clarification_review_prompt_version
            if context.pipeline_versions
            else "clarify-review-10"
        )
        if version in {"clarify-review-13", "clarify-review-14"}:
            return (
                AuthorityDecisionReassessmentSelection
                if context.review_components
                else AuthorityDecisionReviewSelection
            )
        if version == "clarify-review-12" and context.review_components:
            return DecisionReassessmentSelection
        if version in {"clarify-review-11", "clarify-review-12"}:
            return DecisionReviewSelection
        return (
            QuestionReviewSelection
            if source_review_revision(version).version == "clarify-review-10"
            else SourceReviewVerdict
        )

    def request(
        self, question: ClarificationQuestion, context: ClarificationContext
    ) -> StructuredRequest:
        compact: bool = (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version == "clarify-review-14"
        )
        aliases: dict[str, str] = {
            identifier: alias for alias, identifier in context.source_aliases.items()
        }
        fragments: list[ContextSource] = (
            [
                ContextSource(
                    fragment_id=alias,
                    text=fragment.text,
                    location=source_location(fragment.locator)
                    if issubclass(
                        self.schema(context),
                        (DecisionReviewSelection, DecisionReassessmentSelection),
                    )
                    else "",
                )
                for alias, fragment in review_source_bindings(context).items()
            ]
            if issubclass(
                self.schema(context),
                (QuestionReviewSelection, DecisionReviewSelection, DecisionReassessmentSelection),
            )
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
                mandatory_conflict=("confirmed" if question.mandatory_conflict else None)
                if compact
                else question.mandatory_conflict,
                subject_fragment_ids=source_aliases_for_pins(
                    question.sources, context.part.fragments, review_source_bindings(context)
                )
                if context.pipeline_versions is not None
                and context.pipeline_versions.clarification_review_prompt_version
                in {"clarify-review-13", "clarify-review-14"}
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
                    source_review_revision(
                        context.pipeline_versions.clarification_review_prompt_version
                        if context.pipeline_versions
                        else "clarify-review-10"
                    ).text,
                ),
                StructuredMessage(
                    MessageRole.USER,
                    source_review_payload_json(
                        payload,
                        compact=compact,
                        selections=issubclass(
                            self.schema(context),
                            (DecisionReviewSelection, DecisionReassessmentSelection),
                        ),
                    ),
                ),
            ),
            context.profile,
        )

    async def review(
        self,
        question: ClarificationQuestion,
        context: ClarificationContext,
        budget: ExecutionBudget,
    ) -> SourceReviewVerdict:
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
