from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPack,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.extraction_policy import ExtractionPolicy
from solution_architect_ai.application.internal.prompts.revisions import (
    clarification_revision,
    conflict_assessment_revision,
    source_review_revision,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_cache import (
    ClarificationReviewCache,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_budget_builder import (
    ExtractionBudgetBuilder,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_context_assembler import (
    ExtractionContextAssembler,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationMetadata,
    ClarificationQuestion,
    ClarificationReviewCoverage,
    ClarificationView,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    StoredExtractionSummary,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import BudgetUsage
from solution_architect_ai.application.protocols.inbound.document_protocols import (
    DocumentContentReader,
)
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


def answer_review_context(
    original: ClarificationContext, question: ClarificationQuestion, decision: DecisionResult
) -> ClarificationContext:
    return ClarificationContextBuilder().build_fragments(
        original.all_fragments or original.part.fragments,
        list(original.requirements),
        [question],
        [decision],
        original.profile,
        pipeline_versions=original.pipeline_versions,
    )


@dataclass
class ClarificationWorkflow:
    clarification_store_context: StoreContext[ClarificationStore]
    extraction_store_context: StoreContext[ExtractionStore]
    extraction_context_assembler: ExtractionContextAssembler
    extraction_budget_builder: ExtractionBudgetBuilder
    extraction_policy: ExtractionPolicy
    clarification_agent: ClarificationAgent
    documents_service: DocumentContentReader

    async def get(self, run_id: UUID) -> ClarificationView:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            return await store.get(run_id)

    async def review_answers(self, run_id: UUID) -> None:
        view: ClarificationView = await self.get(run_id)
        pending: list[ClarificationQuestion] = [
            question
            for question in view.questions
            if question.status == "answered"
            and question.mandatory_conflict is not None
            and not question.mandatory_conflict_resolved
        ]
        if not pending:
            return
        budget: ExecutionBudget = await self.answer_review_budget(run_id)
        original: ClarificationContext = await self.build_context(run_id, view)
        review: ClarificationReview = ClarificationReview(
            self.clarification_agent,
            ClarificationReviewCache(run_id, self.clarification_store_context),
        )
        question: ClarificationQuestion
        for question in pending:
            decision: DecisionResult = next(
                decision
                for decision in view.decisions
                if decision.question_id == question.id
                and decision.question_revision == question.revision
                and decision.kind == "answer"
            )
            verdict: SourceReviewVerdict = SourceReviewVerdict(
                resolved=False, reason="Нет подтверждения устранения обязательного противоречия"
            )
            windows: list[ClarificationContext] = await self.answer_review_windows(
                review, original, question, decision, budget
            )
            window: ClarificationContext
            for window in windows:
                verdict = await review.review_evidence(question, window, budget, None)
                if verdict.resolved:
                    break
            store: ClarificationStore
            async with self.clarification_store_context.open() as store:
                await store.review_mandatory_answer(run_id, decision, verdict)

    async def answer_review_windows(
        self,
        review: ClarificationReview,
        context: ClarificationContext,
        question: ClarificationQuestion,
        decision: DecisionResult,
        budget: ExecutionBudget,
    ) -> list[ClarificationContext]:
        if context.pipeline_versions is not None and (
            context.pipeline_versions.clarification_review_prompt_version == "clarify-review-2"
        ):
            return await ClarificationContextPlanner(
                self.clarification_agent.structured_output_generator, budget.correction_retries
            ).plan(context)
        return await review.source_review_windows(
            answer_review_context(context, question, decision), question, budget, decision=decision
        )

    async def answer_review_budget(self, run_id: UUID) -> ExecutionBudget:
        extraction_store: ExtractionStore
        async with self.extraction_store_context.open() as extraction_store:
            extraction: ExtractionView = await extraction_store.get(run_id)
            usage: BudgetUsage = await extraction_store.usage(run_id)
        return self.extraction_budget_builder.build_budget(run_id, extraction, usage)

    async def prepare_questions(self, run_id: UUID) -> None:
        view: ClarificationView = await self.get(run_id)
        if view.initialized:
            return
        context: ClarificationContext = await self.build_context(run_id, view)
        extraction_store: ExtractionStore
        async with self.extraction_store_context.open() as extraction_store:
            extraction: ExtractionView = await extraction_store.get(run_id)
            usage: BudgetUsage = await extraction_store.usage(run_id)
        budget: ExecutionBudget = self.extraction_budget_builder.build_budget(
            run_id, extraction, usage
        )
        metadata: ClarificationMetadata = ClarificationMetadata(
            contract_version=(
                context.pipeline_versions.clarification_contract_version or "clarification-1"
                if context.pipeline_versions
                else "clarification-1"
            ),
            prompt_version=clarification_revision(
                context.pipeline_versions.clarification_prompt_version
                if context.pipeline_versions
                else None
            ).version,
            review_prompt_version=source_review_revision(
                context.pipeline_versions.clarification_review_prompt_version
                if context.pipeline_versions
                else None
            ).version,
            context_digest=sha256(context.part.messages[-1].content.encode()).hexdigest(),
            model_profile=context.profile,
            review_start_requests=usage.requests,
            conflict_assessment_prompt_version=conflict_assessment_revision(
                context.pipeline_versions.conflict_assessment_prompt_version
                if context.pipeline_versions
                else None
            ).version,
        )

        if (
            view.metadata is not None
            and view.metadata.review_start_requests is not None
            and (
                view.metadata.context_digest,
                view.metadata.model_profile,
                view.metadata.prompt_version,
                view.metadata.review_prompt_version,
                view.metadata.conflict_assessment_prompt_version,
            )
            == (
                metadata.context_digest,
                metadata.model_profile,
                metadata.prompt_version,
                metadata.review_prompt_version,
                metadata.conflict_assessment_prompt_version,
            )
        ):
            metadata.review_start_requests = view.metadata.review_start_requests

        async def record_progress(coverage: ClarificationReviewCoverage) -> None:
            metadata.coverage = coverage
            clarification_store: ClarificationStore
            async with self.clarification_store_context.open() as clarification_store:
                await clarification_store.set_review_metadata(run_id, metadata)

        result: ClarificationReviewResult = await ClarificationReview(
            self.clarification_agent,
            ClarificationReviewCache(run_id, self.clarification_store_context),
        ).run(context, budget, record_progress, metadata.review_start_requests)
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            await store.save_conflict_assessments(run_id, result.assessments)
            await store.save_questions(run_id, result.questions, metadata)

    async def build_context(self, run_id: UUID, view: ClarificationView) -> ClarificationContext:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            history: list[ClarificationQuestion] = await store.history(run_id)
            decisions: list[DecisionResult] = await store.history_decisions(run_id)
        extraction_store: ExtractionStore
        async with self.extraction_store_context.open() as extraction_store:
            summary: StoredExtractionSummary = await extraction_store.get_status(run_id)
        pack: ContextPack = await self.extraction_context_assembler.context(run_id)
        fragments: tuple[ContextFragment, ...] = tuple(
            fragment for part in pack.parts for fragment in part.fragments
        )
        return ClarificationContextBuilder().build_fragments(
            fragments,
            view.requirements,
            history,
            decisions,
            self.extraction_policy.profile,
            pipeline_versions=summary.pipeline_versions,
        )

    async def waiting(self, run_id: UUID) -> None:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            await store.set_waiting(run_id)

    async def complete(self, run_id: UUID, expected_cycle: int) -> None:
        if (await self.get(run_id)).cycle != expected_cycle:
            return
        # Check immutable originals again after an arbitrarily long human pause.
        store: ExtractionStore
        async with self.extraction_store_context.open() as store:
            versions: list[UUID] = (await store.command(run_id)).version_ids
        version_id: UUID
        for version_id in versions:
            await self.documents_service.read(version_id)
        clarification_store: ClarificationStore
        async with self.clarification_store_context.open() as clarification_store:
            await clarification_store.complete_cycle(run_id, expected_cycle)

    async def acknowledge(self, run_id: UUID, version: int) -> None:
        store: ClarificationStore
        async with self.clarification_store_context.open() as store:
            await store.acknowledge(run_id, version)
