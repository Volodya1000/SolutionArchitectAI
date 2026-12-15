from collections.abc import Awaitable, Callable
from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.agents.clarification_evidence_agent import (
    ClarificationEvidenceAgent,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_question_merge import (
    merge_question_windows,
)
from solution_architect_ai.application.internal.context.clarifications.decision_review_merge import (
    retain_necessary_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    ConflictQuestionPolicy,
    bind_confirmed_conflicts,
)
from solution_architect_ai.application.internal.context.clarifications.question_review_context import (
    with_question_sources,
)
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    DecisionChecks,
    DecisionReassessmentSelection,
    DecisionReviewSelection,
)
from solution_architect_ai.application.internal.models.evidence_recovery import (
    ClarificationEvidenceFailure,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    validate_source_review,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_conflict_review import (
    ClarificationConflictReview,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_cache import (
    ClarificationReviewCache,
    validate_cached_questions,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_progress import (
    ClarificationReviewProgress,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationReviewCoverage,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureStage,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionOutcome,
    DecisionReviewVerdict,
    QuestionReviewVerdict,
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    ClarificationStepResult,
    QuestionWindowResult,
    SourceReviewWindowResult,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


class ClarificationReview:
    def __init__(
        self,
        clarification_agent: ClarificationAgent,
        review_cache: ClarificationReviewCache | None = None,
    ) -> None:
        self.clarification_agent: ClarificationAgent = clarification_agent
        self.clarification_evidence_agent: ClarificationEvidenceAgent = ClarificationEvidenceAgent(
            clarification_agent.structured_output_generator
        )
        self.review_cache: ClarificationReviewCache | None = review_cache

    async def run(
        self,
        original: ClarificationContext,
        budget: ExecutionBudget,
        on_progress: Callable[[ClarificationReviewCoverage], Awaitable[None]] | None = None,
        start_requests: int | None = None,
    ) -> ClarificationReviewResult:
        progress: ClarificationReviewProgress = ClarificationReviewProgress(
            original,
            budget.requests if start_requests is None else start_requests,
            on_progress,
            cumulative_usage=start_requests is not None,
        )
        await progress.publish(budget)
        try:
            return await self.review_context(original, budget, progress)
        except StructuredGenerationFailure:
            await progress.publish(budget)
            raise

    async def review_context(
        self,
        original: ClarificationContext,
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> ClarificationReviewResult:
        planner: ClarificationContextPlanner = ClarificationContextPlanner(
            self.clarification_agent.structured_output_generator,
            budget.correction_retries,
            response_schema=self.clarification_agent.schema(original),
        )
        windows: list[ClarificationContext] = await planner.plan(original)
        questions: list[ClarificationQuestion] = await self.collect_questions(
            windows, budget, progress
        )
        decision_review: bool = issubclass(
            self.clarification_evidence_agent.schema(original),
            (DecisionReviewSelection, DecisionChecks),
        )
        source_conflicts: bool = (
            original.pipeline_versions is not None
            and original.pipeline_versions.clarification_review_prompt_version
            in {"clarify-review-15", "clarify-review-16", "clarify-review-17"}
        )
        conflicts: ClarificationConflictReview = ClarificationConflictReview(
            self.clarification_agent.structured_output_generator, self.review_cache
        )
        assessments: list[ConflictAssessment] = []
        if source_conflicts:
            assessments = await conflicts.run(original, windows, budget, progress, questions)
            questions = self.bind_legacy_pre_review_conflicts(
                original, questions, assessments, decision_review
            )
        disputes: list[ClarificationQuestion] = []
        if decision_review:
            questions = await self.review_decisions(original, questions, budget, progress, disputes)
        if not source_conflicts:
            assessments = await conflicts.run(original, windows, budget, progress, disputes)
        questions = self.bind_conflicts(original, questions, assessments, decision_review)
        if decision_review:
            await progress.publish(budget, complete=True)
            return ClarificationReviewResult(questions, progress.coverage, assessments)
        retained: list[ClarificationQuestion] = []
        question: ClarificationQuestion
        for question in questions:
            if (
                question.status != "open"
                or question.parent_question_id is not None
                or question.mandatory_conflict is not None
                or not await self.has_resolving_evidence(
                    question,
                    windows
                    if (
                        original.pipeline_versions is not None
                        and original.pipeline_versions.clarification_review_prompt_version
                        == "clarify-review-2"
                    )
                    else await self.source_review_windows(original, question, budget),
                    budget,
                    progress,
                )
            ):
                retained.append(question)
        await progress.publish(budget, complete=True)
        return ClarificationReviewResult(retained, progress.coverage, assessments)

    @staticmethod
    def bind_legacy_pre_review_conflicts(
        original: ClarificationContext,
        questions: list[ClarificationQuestion],
        assessments: list[ConflictAssessment],
        decision_review: bool,
    ) -> list[ClarificationQuestion]:
        if (
            original.pipeline_versions is not None
            and original.pipeline_versions.clarification_review_prompt_version
            in {"clarify-review-15", "clarify-review-16"}
        ):
            return ClarificationReview.bind_conflicts(
                original, questions, assessments, decision_review
            )
        return questions

    @staticmethod
    def bind_conflicts(
        original: ClarificationContext,
        questions: list[ClarificationQuestion],
        assessments: list[ConflictAssessment],
        decision_review: bool,
    ) -> list[ClarificationQuestion]:
        return bind_confirmed_conflicts(
            list(original.requirements),
            questions,
            assessments,
            link_source_rules=(
                original.pipeline_versions is None
                or original.pipeline_versions.clarification_review_prompt_version
                != "clarify-review-2"
            ),
            source_fingerprints=fragment_fingerprints(
                original.all_fragments or original.part.fragments
            ),
            question_policy=ConflictQuestionPolicy(
                max(1, original.profile.input_budget // 2),
                decision_review,
                source_choice=original.pipeline_versions is not None
                and original.pipeline_versions.clarification_review_prompt_version
                in {"clarify-review-17", "clarify-review-18"},
            ),
        )

    async def review_decisions(
        self,
        original: ClarificationContext,
        questions: list[ClarificationQuestion],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
        disputes: list[ClarificationQuestion] | None = None,
    ) -> list[ClarificationQuestion]:
        retained: list[ClarificationQuestion] = []
        for question in questions:
            if (
                question.status != "open"
                or question.parent_question_id is not None
                or (
                    original.pipeline_versions is not None
                    and original.pipeline_versions.clarification_review_prompt_version
                    in {"clarify-review-15", "clarify-review-16"}
                    and question.mandatory_conflict is not None
                )
            ):
                retained.append(question)
                continue
            verdicts: list[DecisionReviewVerdict] = await self.decision_verdicts(
                original, question, budget, progress
            )
            kept: list[ClarificationQuestion] = retain_necessary_decisions(verdicts)
            retained.extend(kept)
            if disputes is not None:
                disputed: set[UUID] = {
                    item.question.id
                    for verdict in verdicts
                    for item in verdict.decisions
                    if item.outcome == DecisionOutcome.CONFLICT
                }
                disputes.extend(item for item in kept if item.id in disputed)
        by_id: dict[UUID, list[ClarificationQuestion]] = {}
        for question in retained:
            by_id.setdefault(question.id, []).append(question)
        return [merge_question_windows(group) for group in by_id.values()]

    async def decision_verdicts(
        self,
        original: ClarificationContext,
        question: ClarificationQuestion,
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> list[DecisionReviewVerdict]:
        windows: list[ClarificationContext] = await self.source_review_windows(
            original, question, budget
        )
        frozen_review: bool = (
            original.pipeline_versions is not None
            and original.pipeline_versions.clarification_review_prompt_version
            in {
                "clarify-review-12",
                "clarify-review-13",
                "clarify-review-14",
                "clarify-review-15",
                "clarify-review-16",
                "clarify-review-17",
                "clarify-review-18",
            }
        )
        return (
            await self.review_frozen_windows(original, question, windows, budget, progress)
            if frozen_review
            else [
                await self.review_decision_window(question, context, budget, progress)
                for context in windows
            ]
        )

    async def review_frozen_windows(
        self,
        original: ClarificationContext,
        question: ClarificationQuestion,
        windows: list[ClarificationContext],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> list[DecisionReviewVerdict]:
        first: DecisionReviewVerdict = await self.review_decision_window(
            question, windows[0], budget, progress
        )
        verdicts: list[DecisionReviewVerdict] = [first]
        if len(windows) == 1 or not retain_necessary_decisions(verdicts):
            return verdicts
        windows = await self.source_review_windows(
            replace(original, review_components=tuple(first.decisions)), question, budget
        )
        for context in windows:
            verdicts.append(await self.review_decision_window(question, context, budget, progress))
            if not retain_necessary_decisions(verdicts):
                break
        return verdicts

    async def review_decision_window(
        self,
        question: ClarificationQuestion,
        context: ClarificationContext,
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> DecisionReviewVerdict:
        verdict: SourceReviewVerdict = await self.review_evidence(
            question, context, budget, progress
        )
        if not isinstance(verdict, DecisionReviewVerdict):
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        return verdict

    async def source_review_windows(
        self,
        original: ClarificationContext,
        question: ClarificationQuestion,
        budget: ExecutionBudget,
        *,
        decision: DecisionResult | None = None,
    ) -> list[ClarificationContext]:
        # Review requests contain sources and history, not the candidate registry.
        # Measure that exact request instead of inheriting its much smaller windows.
        def bind(context: ClarificationContext) -> ClarificationContext:
            if issubclass(
                self.clarification_evidence_agent.schema(original),
                (
                    DecisionReviewSelection,
                    DecisionReassessmentSelection,
                    DecisionChecks,
                ),
            ):
                context = with_question_sources(context, question)
                for component in original.review_components:
                    context = with_question_sources(context, component.question)
                context = replace(context, review_components=original.review_components)
            return (
                replace(context, history=(question,), decisions=(decision,))
                if decision
                else context
            )

        def request(context: ClarificationContext) -> StructuredRequest:
            return self.clarification_evidence_agent.request(question, bind(context))

        windows: list[ClarificationContext] = await ClarificationContextPlanner(
            self.clarification_agent.structured_output_generator,
            budget.correction_retries,
            request_builder=request,
            response_schema=self.clarification_evidence_agent.schema(original),
        ).plan(original, include_requirements=False)
        return [bind(context) for context in windows]

    async def collect_questions(
        self,
        windows: list[ClarificationContext],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> list[ClarificationQuestion]:
        questions: dict[str, list[ClarificationQuestion]] = {}
        index: int
        window: ClarificationContext
        question: ClarificationQuestion
        for index, window in enumerate(windows):
            for question in await self.questions_for_window(window, budget, progress):
                questions.setdefault(question.gap_key, []).append(question)
            progress.record(index, windows)
            await progress.publish(budget)
        return [merge_question_windows(questions[key]) for key in sorted(questions)]

    async def questions_for_window(
        self,
        context: ClarificationContext,
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress,
    ) -> list[ClarificationQuestion]:
        budget.check()
        if self.review_cache is None:
            return await self.clarification_agent.clarify(context, budget)
        key: str = self.review_cache.key(
            context,
            StructuredRequest(context.part.messages, context.profile),
            self.clarification_agent.schema(context),
        )
        saved: ClarificationStepResult | None = await self.review_cache.load(key)
        if saved is None:
            before: int = budget.requests
            try:
                questions: list[ClarificationQuestion] = await self.clarification_agent.clarify(
                    context, budget
                )
            except ClarificationEvidenceFailure as error:
                await self.review_cache.save_failure(error, context, key, budget.requests)
                raise
            except StructuredGenerationFailure as error:
                await self.review_cache.save_review_failure(
                    error, key, budget.requests, EvidenceFailureStage.QUESTIONS
                )
                raise
            saved = await self.review_cache.save(
                key,
                QuestionWindowResult(
                    questions=questions,
                    model_requests=budget.requests - before,
                ),
            )
        else:
            progress.restore_requests(saved.model_requests)
        if not isinstance(saved, QuestionWindowResult):
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        validate_cached_questions(saved.questions, context)
        return saved.questions

    @staticmethod
    def unique_review_windows(windows: list[ClarificationContext]) -> list[ClarificationContext]:
        unique: dict[tuple[str, ...], ClarificationContext] = {}
        context: ClarificationContext
        for context in windows:
            identifiers: tuple[str, ...] = (
                tuple(
                    f"{fragment.fragment_id}:{fragment.offset}"
                    for fragment in context.part.fragments
                )
                + tuple(
                    f"{question.id}:{question.revision}" for question in context.payload.history
                )
                + tuple(
                    f"{decision.decision_id}:{decision.revision}"
                    for decision in context.payload.decisions
                )
            )
            unique.setdefault(identifiers, context)
        return list(unique.values())

    async def has_resolving_evidence(
        self,
        question: ClarificationQuestion,
        windows: list[ClarificationContext],
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress | None = None,
    ) -> bool:
        if not question.sources:
            return False
        unique: list[ClarificationContext] = sorted(
            self.unique_review_windows(windows),
            key=lambda context: not self.contains_question_source(question, context),
        )
        context: ClarificationContext
        blocking_verdicts: list[bool | None] = []
        for context in unique:
            verdict: SourceReviewVerdict = await self.review_evidence(
                question, context, budget, progress
            )
            if verdict.resolved or (
                isinstance(verdict, QuestionReviewVerdict) and verdict.unnecessary
            ):
                return True
            blocking_verdicts.append(
                verdict.blocking_justified if isinstance(verdict, QuestionReviewVerdict) else None
            )
        if blocking_verdicts and all(value is False for value in blocking_verdicts):
            question.blocking = False
        return False

    async def review_evidence(
        self,
        question: ClarificationQuestion,
        context: ClarificationContext,
        budget: ExecutionBudget,
        progress: ClarificationReviewProgress | None,
    ) -> SourceReviewVerdict:
        budget.check()
        if self.review_cache is None:
            return await self.clarification_evidence_agent.review(question, context, budget)
        key: str = self.review_cache.key(
            context,
            self.clarification_evidence_agent.request(question, context),
            self.clarification_evidence_agent.schema(context),
            question,
        )
        saved: ClarificationStepResult | None = await self.review_cache.load(key)
        if saved is None:
            before: int = budget.requests
            try:
                verdict: SourceReviewVerdict = await self.clarification_evidence_agent.review(
                    question, context, budget
                )
            except StructuredGenerationFailure as error:
                await self.review_cache.save_review_failure(
                    error, key, budget.requests, EvidenceFailureStage.SOURCE_REVIEW
                )
                raise
            saved = await self.review_cache.save(
                key,
                SourceReviewWindowResult(
                    verdict=verdict,
                    model_requests=budget.requests - before,
                ),
            )
        elif progress is not None:
            progress.restore_requests(saved.model_requests)
        if not isinstance(saved, SourceReviewWindowResult):
            raise StoredExtractionCorrupt("stored_extraction_corrupt")
        validate_source_review(saved.verdict, context, question)
        return saved.verdict

    @staticmethod
    def contains_question_source(
        question: ClarificationQuestion, context: ClarificationContext
    ) -> bool:
        return any(
            source.quote in fragment.text and source.fragment_id == str(fragment.fragment_id)
            for source in question.sources
            for fragment in context.part.fragments
        )
