from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_history_matcher import (
    ClarificationHistoryMatcher,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_question_builder import (
    build_question,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    bind_clarification_selection,
    uses_question_selection,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    BoundOperationSelection,
    ClarificationSelection,
    ClarificationSet,
    OperationSelection,
    RowSelection,
    SelectedQuestions,
    TableSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.evidence_recovery import (
    ClarificationEvidenceFailure,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.revisions import questions_contract
from solution_architect_ai.application.internal.validation.clarification_validation import (
    validate_clarifications,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)


def selection_schema(
    context: ClarificationContext,
) -> type[SelectedQuestions]:
    if not context.payload.review_rows:
        return ClarificationSelection
    if questions_contract(context.pipeline_versions).bind_result:
        return BoundOperationSelection
    if questions_contract(context.pipeline_versions).classify_result:
        return OperationSelection
    return (
        TableSelection
        if questions_contract(context.pipeline_versions).separate_conflicts
        else RowSelection
    )


class ClarificationAgent:
    def __init__(self, structured_output_generator: StructuredOutputGenerator) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator

    async def clarify(
        self, context: ClarificationContext, budget: ExecutionBudget
    ) -> list[ClarificationQuestion]:
        # Every question must depend on a requirement in this window. Background
        # still participates in source review, but cannot supply an invented ID.
        if not context.requirement_ids:
            return map_clarification_questions(ClarificationSet(questions=[]), context)
        if uses_question_selection(context):
            return await self.clarify_selection(context, budget)
        last_payload: ClarificationSet | None = None

        def validate(payload: ClarificationSet) -> None:
            nonlocal last_payload
            last_payload = payload
            validate_clarifications(payload, context)

        try:
            payload: ClarificationSet = await self.structured_output_generator.generate(
                context.part.request(context.profile),
                ClarificationSet,
                budget,
                validator=validate,
            )
        except StructuredGenerationFailure as error:
            if error.reason == StructuredErrorCode.EVIDENCE_INVALID and last_payload is not None:
                raise ClarificationEvidenceFailure(last_payload, error.diagnostic) from None
            raise
        return map_clarification_questions(payload, context)

    @staticmethod
    def schema(
        context: ClarificationContext,
    ) -> type[ClarificationSet | SelectedQuestions]:
        return selection_schema(context) if uses_question_selection(context) else ClarificationSet

    async def clarify_selection(
        self, context: ClarificationContext, budget: ExecutionBudget
    ) -> list[ClarificationQuestion]:
        context = replace(
            context, requirement_ids=frozenset(str(item.id) for item in context.requirements)
        )

        def validate(selection: SelectedQuestions) -> None:
            validate_clarifications(bind_clarification_selection(selection, context), context)

        selection: SelectedQuestions = await self.structured_output_generator.generate(
            context.part.request(context.profile),
            selection_schema(context),
            budget,
            validator=validate,
        )
        return map_clarification_questions(
            bind_clarification_selection(selection, context), context
        )


def map_clarification_questions(
    payload: ClarificationSet, context: ClarificationContext
) -> list[ClarificationQuestion]:
    existing: dict[str, ClarificationQuestion] = {
        question.gap_key: question for question in context.history
    }
    matcher: ClarificationHistoryMatcher = ClarificationHistoryMatcher(
        context.all_fragments or context.part.fragments, context.requirements
    )
    questions: list[ClarificationQuestion] = [
        build_question(candidate, context, existing, matcher) for candidate in payload.questions
    ]
    emitted: set[UUID] = {question.id for question in questions}
    previous_question: ClarificationQuestion
    for previous_question in context.history:
        if previous_question.id in emitted or (
            previous_question.status == "open" and previous_question.parent_question_id is None
        ):
            continue
        carried: ClarificationQuestion | None = matcher.rebind(previous_question)
        if carried is not None:
            questions.append(carried)
    return questions
