from functools import partial

from solution_architect_ai.application.internal.context.clarifications.clarification_decision_selector import (
    applicable_review_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    humanize_source_labels,
    source_location,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ContextSource,
    DecisionHistoryContext,
)
from solution_architect_ai.application.internal.models.conflict_agent_models import (
    ConflictAssessmentPayload,
    ConflictAssessmentSelection,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.revisions import (
    conflict_assessment_revision,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.conflict_selection import (
    bind_conflict_selection,
    candidate_source_ids,
    validate_bound_conflict_evidence,
    validate_conflict_selection,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import EvidenceStatus


def validate_conflict_assessment(
    verdict: ConflictAssessmentVerdict,
    context: ClarificationContext,
    requirement: RequirementView | None = None,
) -> None:
    index: int
    evidence: Evidence
    sources: list[SourceRef] = []
    for index, evidence in enumerate(verdict.evidence):
        source: SourceRef = verify_evidence(resolve_evidence(evidence, context), context.part)
        if source.status != EvidenceStatus.VERIFIED:
            raise EvidenceValidationFailure(
                f"evidence.{index}", source.reason or "unverified evidence", source
            )
        sources.append(source)
    if (
        requirement is not None
        and ConflictAssessmentAgent.schema(context) == ConflictAssessmentSelection
    ):
        validate_bound_conflict_evidence(verdict, sources, requirement, context)


class ConflictAssessmentAgent:
    def __init__(self, generator: StructuredOutputGenerator) -> None:
        self.generator: StructuredOutputGenerator = generator

    @staticmethod
    def schema(
        context: ClarificationContext,
    ) -> type[ConflictAssessmentSelection | ConflictAssessmentVerdict]:
        return (
            ConflictAssessmentSelection
            if context.pipeline_versions is not None
            and context.pipeline_versions.conflict_assessment_prompt_version
            in {"conflict-assessment-3", "conflict-assessment-4"}
            else ConflictAssessmentVerdict
        )

    @staticmethod
    def request(requirement: RequirementView, context: ClarificationContext) -> StructuredRequest:
        current: bool = (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version
            in {"clarify-review-15", "clarify-review-16", "clarify-review-17", "clarify-review-18"}
        )
        payload: ConflictAssessmentPayload = ConflictAssessmentPayload(
            candidate_description=requirement.normalized_text,
            decisions=[
                DecisionHistoryContext.from_decision(item)
                for item in applicable_review_decisions(context)
            ]
            if context.pipeline_versions is not None
            and context.pipeline_versions.conflict_assessment_prompt_version
            == "conflict-assessment-4"
            else [],
            candidate_fragment_ids=candidate_source_ids(requirement, context)
            if ConflictAssessmentAgent.schema(context) == ConflictAssessmentSelection
            else [],
            fragments=[
                ContextSource(
                    fragment_id=alias,
                    text=fragment.text,
                    location=source_location(fragment.locator) if fragment.locator.section else "",
                )
                for alias, fragment in review_source_bindings(context).items()
            ]
            if current
            else context.payload.fragments,
        )
        return StructuredRequest(
            (
                StructuredMessage(
                    MessageRole.SYSTEM,
                    conflict_assessment_revision(
                        context.pipeline_versions.conflict_assessment_prompt_version
                        if context.pipeline_versions
                        else "conflict-assessment-2"
                    ).text,
                ),
                StructuredMessage(MessageRole.USER, payload.model_dump_json()),
            ),
            context.profile,
        )

    async def assess(
        self, requirement: RequirementView, context: ClarificationContext, budget: ExecutionBudget
    ) -> ConflictAssessmentVerdict:
        verdict: ConflictAssessmentVerdict
        if self.schema(context) == ConflictAssessmentSelection:
            selection: ConflictAssessmentSelection = await self.generator.generate(
                self.request(requirement, context),
                ConflictAssessmentSelection,
                budget,
                validator=partial(
                    validate_conflict_selection, requirement=requirement, context=context
                ),
            )
            verdict = bind_conflict_selection(selection, requirement, context)
            validate_conflict_assessment(verdict, context)
        else:
            verdict = await self.generator.generate(
                self.request(requirement, context),
                ConflictAssessmentVerdict,
                budget,
                validator=partial(validate_conflict_assessment, context=context),
            )
        if (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version
            in {
                "clarify-review-11",
                "clarify-review-15",
                "clarify-review-16",
                "clarify-review-17",
                "clarify-review-18",
            }
        ):
            verdict.reason = humanize_source_labels(verdict.reason, context)
        return verdict
