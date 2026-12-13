from functools import partial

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
)
from solution_architect_ai.application.internal.models.conflict_agent_models import (
    ConflictAssessmentPayload,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.revisions import (
    conflict_assessment_revision,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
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
    verdict: ConflictAssessmentVerdict, context: ClarificationContext
) -> None:
    index: int
    evidence: Evidence
    for index, evidence in enumerate(verdict.evidence):
        source: SourceRef = verify_evidence(resolve_evidence(evidence, context), context.part)
        if source.status != EvidenceStatus.VERIFIED:
            raise EvidenceValidationFailure(
                f"evidence.{index}", source.reason or "unverified evidence", source
            )


class ConflictAssessmentAgent:
    def __init__(self, generator: StructuredOutputGenerator) -> None:
        self.generator: StructuredOutputGenerator = generator

    @staticmethod
    def request(requirement: RequirementView, context: ClarificationContext) -> StructuredRequest:
        current: bool = (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version
            in {"clarify-review-15", "clarify-review-16"}
        )
        payload: ConflictAssessmentPayload = ConflictAssessmentPayload(
            candidate_description=requirement.normalized_text,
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
                        else None
                    ).text,
                ),
                StructuredMessage(MessageRole.USER, payload.model_dump_json()),
            ),
            context.profile,
        )

    async def assess(
        self, requirement: RequirementView, context: ClarificationContext, budget: ExecutionBudget
    ) -> ConflictAssessmentVerdict:
        verdict: ConflictAssessmentVerdict = await self.generator.generate(
            self.request(requirement, context),
            ConflictAssessmentVerdict,
            budget,
            validator=partial(validate_conflict_assessment, context=context),
        )
        if (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version
            in {"clarify-review-11", "clarify-review-15", "clarify-review-16"}
        ):
            verdict.reason = humanize_source_labels(verdict.reason, context)
        return verdict
