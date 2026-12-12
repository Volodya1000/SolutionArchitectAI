from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.errors.extraction_retry_errors import ExtractionRetryConflict
from solution_architect_ai.application.internal.agents.clarification_agent import (
    map_clarification_questions,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
    QuestionCandidate,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.policies.extraction_policy import ExtractionPolicy
from solution_architect_ai.application.internal.validation.clarification_validation import (
    validate_clarifications,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_cache import (
    ClarificationReviewCache,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    ClarificationWorkflow,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureReason,
    EvidenceFailureStage,
    SourceCorrection,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    QuestionWindowResult,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    CorrectedQuestionStep,
    EvidenceCorrectionAudit,
    EvidenceFailureRecord,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


def correct_question_source(
    failure: EvidenceFailureRecord,
    command: SourceCorrection,
    context: ClarificationContext,
    actor: ActorContext,
) -> CorrectedQuestionStep:
    corrected: SourceRef | None = next(
        (
            source
            for source in failure.view.matching_sources
            if source.fragment_id == command.fragment_id
        ),
        None,
    )
    if (
        failure.view.id != command.failure_id
        or corrected is None
        or failure.view.stage != EvidenceFailureStage.QUESTIONS
        or failure.view.reason != EvidenceFailureReason.QUOTE_NOT_IN_CONTEXT
    ):
        raise ExtractionRetryConflict("source_correction_invalid")
    payload: ClarificationSet = ClarificationSet.model_validate_json(failure.payload_json)
    candidate: QuestionCandidate = payload.questions[failure.question_index]
    evidence: list[Evidence] = list(candidate.evidence)
    original: Evidence = evidence[failure.evidence_index]
    fresh: SourceRef = verify_evidence(
        Evidence(fragment_id=corrected.fragment_id, quote=original.quote), context.part
    )
    # The server owns the quote. A command can only rebind its location.
    if (
        original.quote != failure.view.source.quote
        or corrected.quote != original.quote
        or fresh != corrected
        or (fresh.file_id, fresh.version_id, fresh.sha256)
        != (failure.view.source.file_id, failure.view.source.version_id, failure.view.source.sha256)
    ):
        raise ExtractionRetryConflict("source_correction_invalid")
    evidence[failure.evidence_index] = Evidence(
        fragment_id=corrected.fragment_id, quote=original.quote
    )
    replacement: QuestionCandidate = QuestionCandidate.model_validate(
        {**candidate.model_dump(), "evidence": evidence}
    )
    questions: list[QuestionCandidate] = list(payload.questions)
    questions[failure.question_index] = replacement
    payload = ClarificationSet(questions=questions)
    try:
        validate_clarifications(payload, context)
    except EvidenceValidationFailure:
        raise ExtractionRetryConflict("source_correction_invalid") from None
    return CorrectedQuestionStep(
        step_key=failure.step_key,
        result=QuestionWindowResult(questions=map_clarification_questions(payload, context)),
        audit=EvidenceCorrectionAudit(
            failure_id=failure.view.id,
            actor_id=actor.id,
            actor_name=actor.name,
            reason=command.reason,
            previous_source=failure.view.source,
            corrected_source=corrected,
        ),
    )


@dataclass
class ClarificationSourceCorrection:
    clarification_workflow: ClarificationWorkflow
    structured_output_generator: StructuredOutputGenerator
    extraction_policy: ExtractionPolicy

    async def prepare(
        self,
        run_id: UUID,
        failure: EvidenceFailureRecord,
        command: SourceCorrection,
        actor: ActorContext,
    ) -> CorrectedQuestionStep:
        context: ClarificationContext = await self.clarification_workflow.build_context(
            run_id, await self.clarification_workflow.get(run_id)
        )
        windows: list[ClarificationContext] = await ClarificationContextPlanner(
            self.structured_output_generator, self.extraction_policy.validation_retries
        ).plan(context)
        window: ClarificationContext
        for window in windows:
            key: str = ClarificationReviewCache.key(
                window, StructuredRequest(window.part.messages, window.profile), ClarificationSet
            )
            if key == failure.step_key:
                return correct_question_source(failure, command, window, actor)
        raise ExtractionRetryConflict("context_changed")
