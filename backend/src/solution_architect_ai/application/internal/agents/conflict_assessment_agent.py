from functools import partial

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.conflict_agent_models import (
    ConflictAssessmentPayload,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.conflict_assessment_prompt import (
    CONFLICT_ASSESSMENT_PROMPT,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.requirements import EvidenceStatus


def validate_conflict_assessment(
    verdict: ConflictAssessmentVerdict, context: ClarificationContext
) -> None:
    if any(
        verify_evidence(resolve_evidence(item, context), context.part).status
        != EvidenceStatus.VERIFIED
        for item in verdict.evidence
    ):
        raise ValueError("Conflict assessment evidence is not authentic to this source window")


class ConflictAssessmentAgent:
    def __init__(self, generator: StructuredOutputGenerator) -> None:
        self.generator: StructuredOutputGenerator = generator

    @staticmethod
    def request(requirement: RequirementView, context: ClarificationContext) -> StructuredRequest:
        payload: ConflictAssessmentPayload = ConflictAssessmentPayload(
            candidate_description=requirement.normalized_text,
            fragments=context.payload.fragments,
        )
        return StructuredRequest(
            (
                StructuredMessage(MessageRole.SYSTEM, CONFLICT_ASSESSMENT_PROMPT),
                StructuredMessage(MessageRole.USER, payload.model_dump_json()),
            ),
            context.profile,
        )

    async def assess(
        self, requirement: RequirementView, context: ClarificationContext, budget: ExecutionBudget
    ) -> ConflictAssessmentVerdict:
        return await self.generator.generate(
            self.request(requirement, context),
            ConflictAssessmentVerdict,
            budget,
            validator=partial(validate_conflict_assessment, context=context),
        )
