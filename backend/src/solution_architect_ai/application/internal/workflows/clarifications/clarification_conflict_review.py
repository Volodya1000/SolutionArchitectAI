from uuid import UUID

from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.errors.structured_errors import (
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.conflict_assessment_agent import (
    ConflictAssessmentAgent,
    validate_conflict_assessment,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_history_matcher import (
    ClarificationHistoryMatcher,
)
from solution_architect_ai.application.internal.context.clarifications.conflict_assessment_merge import (
    record_conflict_assessment,
    summarize_conflict_assessment,
)
from solution_architect_ai.application.internal.context.clarifications.question_conflict_candidates import (
    question_conflict_candidates,
)
from solution_architect_ai.application.internal.context.clarifications.question_review_context import (
    with_question_sources,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_cache import (
    ClarificationReviewCache,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_progress import (
    ClarificationReviewProgress,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureStage,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    ClarificationStepResult,
    ConflictAssessmentWindowResult,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


class ClarificationConflictReview:
    def __init__(
        self, generator: StructuredOutputGenerator, cache: ClarificationReviewCache | None
    ) -> None:
        self.agent: ConflictAssessmentAgent = ConflictAssessmentAgent(generator)
        self.cache: ClarificationReviewCache | None = cache

    async def assess(
        self,
        requirement: RequirementView,
        windows: list[ClarificationContext],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
        *,
        stop_refuted: bool = False,
    ) -> ConflictAssessment:
        if not requirement.sources or any(
            source.status != EvidenceStatus.VERIFIED for source in requirement.sources
        ):
            return ConflictAssessment(
                requirement_id=requirement.id,
                status="candidate",
                reason="Источники кандидата не верифицированы",
                sources=requirement.sources,
            )
        verdicts: list[ConflictAssessmentVerdict] = []
        sources: list[SourceRef] = []
        context: ClarificationContext
        for context in windows:
            verdict: ConflictAssessmentVerdict = await self.window(
                requirement, context, budget, progress
            )
            verdicts.append(verdict)
            sources.extend(
                verify_evidence(resolve_evidence(item, context), context.part)
                for item in verdict.evidence
            )
            if stop_refuted and verdict.status == "refuted":
                break
        return summarize_conflict_assessment(requirement, verdicts, sources)

    async def window(
        self,
        requirement: RequirementView,
        context: ClarificationContext,
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> ConflictAssessmentVerdict:
        budget.check()
        if self.cache is None:
            return await self.agent.assess(requirement, context, budget)
        key: str = self.cache.key(
            context,
            self.agent.request(requirement, context),
            self.agent.schema(context),
            requirement,
        )
        saved: ClarificationStepResult | None = await self.cache.load(key)
        if saved is None:
            before: int = budget.requests
            try:
                verdict: ConflictAssessmentVerdict = await self.agent.assess(
                    requirement, context, budget
                )
            except StructuredGenerationFailure as error:
                await self.cache.save_review_failure(
                    error, key, budget.requests, EvidenceFailureStage.CONFLICT_ASSESSMENT
                )
                raise
            saved = await self.cache.save(
                key,
                ConflictAssessmentWindowResult(
                    verdict=verdict, model_requests=budget.requests - before
                ),
            )
        else:
            progress.restore_requests(saved.model_requests)
        if not isinstance(saved, ConflictAssessmentWindowResult):
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        validate_conflict_assessment(saved.verdict, context, requirement)
        return saved.verdict

    async def run(
        self,
        context: ClarificationContext,
        windows: list[ClarificationContext],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
        proposed: list[ClarificationQuestion] | None = None,
    ) -> list[ConflictAssessment]:
        current: bool = (
            context.pipeline_versions is not None
            and context.pipeline_versions.clarification_review_prompt_version == "clarify-review-18"
        )
        established: set[UUID] = {
            identifier
            for question in context.history
            if question.mandatory_conflict is not None
            for identifier in question.requirement_ids
        }
        if current:
            matcher: ClarificationHistoryMatcher = ClarificationHistoryMatcher(
                context.all_fragments or context.part.fragments, context.requirements
            )
            established.update(
                identifier
                for question in context.history
                if question.mandatory_conflict_resolved
                and (rebound := matcher.rebind(question)) is not None
                for identifier in rebound.requirement_ids
            )
        assessments: list[ConflictAssessment] = [
            await self.assess(requirement, windows, budget, progress)
            for requirement in context.requirements
            if requirement.category == RequirementCategory.CONTRADICTION
            and requirement.id not in established
        ]
        candidates: list[ClarificationQuestion] = proposed or []
        if not current:
            if (
                context.pipeline_versions is None
                or context.pipeline_versions.clarification_review_prompt_version
                not in {"clarify-review-15", "clarify-review-16", "clarify-review-17"}
            ):
                return assessments
            # Replay only: pre-18 checkpoints have no explicit conflict disposition.
            candidates = [
                item for item in [*context.history, *candidates] if len(item.requirement_ids) >= 2
            ]
        return await self.include_proposed(
            context, candidates, assessments, budget, progress, established
        )

    async def include_proposed(
        self,
        context: ClarificationContext,
        proposed: list[ClarificationQuestion],
        assessments: list[ConflictAssessment],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
        established: set[UUID],
    ) -> list[ConflictAssessment]:
        by_id: dict[UUID, ConflictAssessment] = {item.requirement_id: item for item in assessments}
        explicit: frozenset[UUID] = frozenset(item.id for item in proposed)
        for candidate in question_conflict_candidates(
            context, proposed, established, disputed=explicit
        ):
            if any(
                assessment.status == "confirmed"
                and all(pin in candidate.question.sources for pin in assessment.sources)
                for assessment in assessments
            ):
                continue
            selected: list[ClarificationContext] = await self.question_windows(
                context, candidate.question, candidate.requirement, budget
            )
            assessment: ConflictAssessment = await self.assess(
                candidate.requirement, selected, budget, progress, stop_refuted=True
            )
            record_conflict_assessment(by_id, assessment)
        return list(by_id.values())

    async def question_windows(
        self,
        original: ClarificationContext,
        question: ClarificationQuestion,
        requirement: RequirementView,
        budget: ExecutionBudget,
    ) -> list[ClarificationContext]:
        def request(context: ClarificationContext) -> StructuredRequest:
            return self.agent.request(requirement, with_question_sources(context, question))

        windows: list[ClarificationContext] = await ClarificationContextPlanner(
            self.agent.generator,
            budget.correction_retries,
            request_builder=request,
            response_schema=self.agent.schema(original),
        ).plan(original, include_requirements=False)
        return [with_question_sources(context, question) for context in windows]
