from functools import partial

from dishka import Provider, Scope, provide
from dishka.dependency_source import CompositeDependencySource
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.agents.answer_agent import AnswerAgent
from solution_architect_ai.application.internal.agents.assumption_agent import AssumptionAgent
from solution_architect_ai.application.internal.agents.requirement_refinement_agent import (
    RequirementRefinementAgent,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.discussion.discussion_context_builder import (
    DiscussionContextBuilder,
)
from solution_architect_ai.application.internal.context.discussion.task_requirements import (
    TaskRequirementsReader,
)
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.protocols.outbound.answer_review_protocols import (
    AnswerReviewStore,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
    DiscussionStore,
    ModelDataReader,
)
from solution_architect_ai.application.protocols.outbound.requirement_refinement_protocols import (
    RequirementRefinementStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.decision_memory_service import DecisionMemoryService
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.application.services.requirement_refinement_service import (
    RequirementRefinementService,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from solution_architect_ai.persistence.architecture.store import SqlAlchemyArchitectureStore
from solution_architect_ai.persistence.discussions.answer_reviews import SqlAnswerReviewStore
from solution_architect_ai.persistence.discussions.requirement_refinements import (
    SqlRequirementRefinementStore,
)
from solution_architect_ai.persistence.discussions.store import SqlAlchemyDiscussionStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


class DiscussionProvider(Provider):
    @provide(scope=Scope.APP)
    def optional_model_data(self) -> ModelDataReader | None:
        return None

    @provide(scope=Scope.APP, override=True)
    def optional_discussion_context(
        self, discussion_context: DiscussionContext
    ) -> DiscussionContext | None:
        return discussion_context

    @provide(scope=Scope.APP)
    def discussion_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[DiscussionStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlAlchemyDiscussionStore, actor=actor)
        )

    @provide(scope=Scope.APP)
    def decision_memory(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> DecisionMemoryService:
        return DecisionMemoryService(
            SqlAlchemyStoreContext(
                database_sessions, partial(SqlAlchemyArchitectureStore, actor=actor)
            ),
            JsonArchitectureCodec(),
            actor.task_id,
        )

    @provide(scope=Scope.APP)
    def optional_decision_memory(
        self, memory: DecisionMemoryService
    ) -> DecisionMemoryService | None:
        return memory

    discussion_service: CompositeDependencySource = provide(DiscussionService, scope=Scope.APP)
    task_requirements: CompositeDependencySource = provide(TaskRequirementsReader, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def discussion_context(
        self,
        discussion_service: DiscussionService,
        discussion_store_context: StoreContext[DiscussionStore],
        clarification_service: ClarificationService,
        decision_memory: DecisionMemoryService | None,
        refinements: StoreContext[RequirementRefinementStore],
        task_requirements: TaskRequirementsReader,
    ) -> DiscussionContext:
        return DiscussionContextBuilder(
            discussion_service,
            discussion_store_context,
            clarification_service,
            decision_memory,
            refinements,
            task_requirements,
        )

    @provide(scope=Scope.APP)
    def review_store(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[AnswerReviewStore]:
        return SqlAlchemyStoreContext(database_sessions, partial(SqlAnswerReviewStore, actor=actor))

    review_generation: CompositeDependencySource = provide(ReviewGeneration, scope=Scope.APP)
    assumption_agent: CompositeDependencySource = provide(AssumptionAgent, scope=Scope.APP)
    answer_agent: CompositeDependencySource = provide(AnswerAgent, scope=Scope.APP)
    answer_review_service: CompositeDependencySource = provide(AnswerReviewService, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def refinement_store(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[RequirementRefinementStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlRequirementRefinementStore, actor=actor)
        )

    refinement_agent: CompositeDependencySource = provide(
        RequirementRefinementAgent, scope=Scope.APP
    )
    refinement_service: CompositeDependencySource = provide(
        RequirementRefinementService, scope=Scope.APP
    )
