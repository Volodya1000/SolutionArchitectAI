import json
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack
from functools import partial
from hashlib import sha256

from dishka import Scope, provide
from dishka.dependency_source import CompositeDependencySource
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.agents.requirements_extraction_agent import (
    RequirementsExtractionAgent,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.context_models import ContextPolicy
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.policies.extraction_policy import ExtractionPolicy
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.clarifications.clarification_source_correction import (
    ClarificationSourceCorrection,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_workflow import (
    ClarificationWorkflow,
)
from solution_architect_ai.application.internal.workflows.extraction.execution import (
    ExtractionExecutionWorkflow,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_budget_builder import (
    ExtractionBudgetBuilder,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_context_assembler import (
    ExtractionContextAssembler,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_finalizer import (
    ExtractionFinalizer,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_part_extractor import (
    ExtractionPartExtractor,
)
from solution_architect_ai.application.internal.workflows.extraction.extraction_steps import (
    ExtractionSteps,
)
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.extraction_models import StoredModelProfile
from solution_architect_ai.application.models.inbound.model_profile import (
    StructuredMode,
)
from solution_architect_ai.application.protocols.outbound.brief_protocols import (
    RequirementBriefStore,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import (
    HeartbeatScheduler,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import LLM
from solution_architect_ai.application.protocols.outbound.clarification_protocols import (
    ClarificationStore,
)
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.extraction_protocols import (
    ExtractionGraph,
    ExtractionStore,
)
from solution_architect_ai.application.protocols.outbound.extraction_retry_protocols import (
    ExtractionRetryStore,
)
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetryExecutor
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    ResponseDecoder,
    StructuredModel,
)
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.application.services.model_connection_service import (
    ModelConnectionService,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.database import database_url
from solution_architect_ai.di.model_profiles import connection_info, generation_profile
from solution_architect_ai.di.providers.clarifications import ClarificationProvider
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.extraction_graph import LangGraphExtraction
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker
from solution_architect_ai.infrastructure.workers.heartbeat import AsyncioHeartbeatScheduler
from solution_architect_ai.persistence.extractions.extraction_retry_store import (
    SqlAlchemyExtractionRetryStore,
)
from solution_architect_ai.persistence.extractions.extraction_store import SqlAlchemyExtractionStore
from solution_architect_ai.persistence.extractions.requirement_briefs import (
    SqlAlchemyRequirementBriefStore,
)
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


def profile_digest(settings: Settings) -> str:
    profile: dict[str, object] = settings.llm.model_dump(mode="json", exclude={"api_key"})
    return sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()


class ExtractionProvider(ClarificationProvider):
    @provide(scope=Scope.APP)
    def model_connection_service(
        self,
        settings: Settings,
        chat: LLM,
        structured: StructuredModel,
        decoder: ResponseDecoder,
        runtime: GenerationRuntime,
    ) -> ModelConnectionService:
        return ModelConnectionService(
            connection_info(settings.llm),
            generation_profile(settings.llm),
            chat,
            structured,
            decoder,
            runtime,
        )

    @provide(scope=Scope.APP)
    def extraction_retry_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[ExtractionRetryStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlAlchemyExtractionRetryStore, task_id=actor.task_id)
        )

    extraction_retry_service: CompositeDependencySource = provide(
        ExtractionRetryService, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    def brief_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession], actor: ActorContext
    ) -> StoreContext[RequirementBriefStore]:
        return SqlAlchemyStoreContext(
            database_sessions, partial(SqlAlchemyRequirementBriefStore, task_id=actor.task_id)
        )

    review_generation: CompositeDependencySource = provide(ReviewGeneration, scope=Scope.APP)
    requirement_brief_service: CompositeDependencySource = provide(
        RequirementBriefService, scope=Scope.APP
    )
    clarification_source_correction: CompositeDependencySource = provide(
        ClarificationSourceCorrection, scope=Scope.APP
    )

    extraction_budget_builder: CompositeDependencySource = provide(
        ExtractionBudgetBuilder, scope=Scope.APP
    )
    extraction_context_assembler: CompositeDependencySource = provide(
        ExtractionContextAssembler, scope=Scope.APP
    )
    extraction_part_extractor: CompositeDependencySource = provide(
        ExtractionPartExtractor, scope=Scope.APP
    )
    extraction_finalizer: CompositeDependencySource = provide(ExtractionFinalizer, scope=Scope.APP)

    clarification_agent: CompositeDependencySource = provide(ClarificationAgent, scope=Scope.APP)

    clarification_workflow: CompositeDependencySource = provide(
        ClarificationWorkflow, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    def extraction_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[ExtractionStore]:
        return SqlAlchemyStoreContext(database_sessions, SqlAlchemyExtractionStore)

    @provide(scope=Scope.APP)
    def structured_model(self, settings: Settings, clients: LLMHttpClients) -> StructuredModel:
        profile: LLMSettings = settings.llm
        model: ChatOpenAI = ChatOpenAI(
            model=profile.model,
            base_url=profile.base_url,
            api_key=profile.api_key or "local-no-external-key",
            temperature=profile.temperature,
            max_completion_tokens=profile.output_limit,
            max_retries=0,
            timeout=profile.retry.request_timeout_seconds,
            http_async_client=clients.asynchronous,
            http_client=clients.synchronous,
            http_socket_options=(),
            streaming=False,
            stream_usage=False,
        )
        return LangChainStructuredModel(model)

    @provide(scope=Scope.APP)
    def structured_output_generator(
        self,
        settings: Settings,
        retry_executor: RetryExecutor,
        technical_execution: TechnicalExecution,
        response_decoder: ResponseDecoder,
        structured_model: StructuredModel,
    ) -> StructuredOutputGenerator:
        profile: LLMSettings = settings.llm
        generation_policy: GenerationPolicy = GenerationPolicy(
            profile.concurrency,
            profile.retry.deadline_seconds,
            profile.retry.network_retries,
            profile.retry.max_total_requests,
            profile.retry.backoff_initial,
            generation_profile(profile).input_budget,
            profile.retry.backoff_max,
            profile.retry.jitter,
        )
        return StructuredOutputGenerator(
            structured_model,
            generation_policy,
            LangChainTokenCounter(
                profile.approximate_chars_per_token,
                chat_prompt=False,
                encoding_name=profile.tokenizer_encoding,
            ),
            retry_executor,
            technical_execution,
            response_decoder,
        )

    @provide(scope=Scope.APP)
    def extraction_context_builder(self, settings: Settings) -> ExtractionContextBuilder:
        profile: LLMSettings = settings.llm
        return ExtractionContextBuilder(
            LangChainTokenCounter(
                profile.approximate_chars_per_token,
                chat_prompt=False,
                encoding_name=profile.tokenizer_encoding,
            ),
            ContextPolicy(
                profile.context_window,
                profile.output_limit,
                profile.service_tokens,
                StructuredMode(profile.structured_mode),
                profile.retry.validation_retries,
                profile.input_limit,
                profile.shared_context,
                profile.response_expansion,
            ),
        )

    requirements_extraction_agent: CompositeDependencySource = provide(
        RequirementsExtractionAgent, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    def extraction_policy(self, settings: Settings) -> ExtractionPolicy:
        profile: LLMSettings = settings.llm
        return ExtractionPolicy(
            generation_profile(profile),
            profile_digest(settings),
            DEFAULT_TASK_ID,
            profile.retry.max_total_requests,
            profile.retry.deadline_seconds,
            profile.retry.request_timeout_seconds,
            profile.retry.network_retries,
            profile.retry.validation_retries,
        )

    extraction_steps: CompositeDependencySource = provide(ExtractionSteps, scope=Scope.APP)

    @provide(scope=Scope.APP)
    async def extraction_checkpointer(
        self, settings: Settings
    ) -> AsyncGenerator[AsyncPostgresSaver]:
        dsn: str = (
            database_url(settings)
            .set(drivername="postgresql")
            .render_as_string(hide_password=False)
        )
        serde: JsonPlusSerializer = JsonPlusSerializer(
            pickle_fallback=False, allowed_json_modules=[], allowed_msgpack_modules=[]
        )
        stack: AsyncExitStack
        async with AsyncExitStack() as stack:
            pool: AsyncConnectionPool[
                AsyncConnection[dict[str, object]]
            ] = await stack.enter_async_context(
                AsyncConnectionPool[AsyncConnection[dict[str, object]]](
                    conninfo=dsn,
                    min_size=1,
                    max_size=2,
                    timeout=3,
                    kwargs={"autocommit": True, "row_factory": dict_row},
                    check=AsyncConnectionPool.check_connection,
                    open=False,
                )
            )
            saver: AsyncPostgresSaver = AsyncPostgresSaver(pool, serde=serde)
            yield saver

    @provide(scope=Scope.APP)
    def extraction_graph(
        self,
        extraction_steps: ExtractionSteps,
        checkpointer: AsyncPostgresSaver,
        clarification_workflow: ClarificationWorkflow,
    ) -> ExtractionGraph:
        return LangGraphExtraction(extraction_steps, checkpointer, clarification_workflow)

    @provide(scope=Scope.APP)
    def extraction_service(
        self,
        extraction_store_context: StoreContext[ExtractionStore],
        documents_service: DocumentService,
        settings: Settings,
    ) -> RequirementsExtractionService:
        model_profile: StoredModelProfile = StoredModelProfile.model_validate(
            settings.llm.model_dump(mode="json", exclude={"api_key"})
        )
        return RequirementsExtractionService(
            extraction_store_context, documents_service, model_profile, profile_digest(settings)
        )

    heartbeat_scheduler: CompositeDependencySource = provide(
        AsyncioHeartbeatScheduler, provides=HeartbeatScheduler, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    def extraction_workflow(
        self,
        *,
        extraction_store_context: StoreContext[ExtractionStore],
        extraction_graph: ExtractionGraph,
        runtime: GenerationRuntime,
        settings: Settings,
        clarification_store_context: StoreContext[ClarificationStore],
        heartbeat_scheduler: HeartbeatScheduler,
    ) -> ExtractionExecutionWorkflow:
        return ExtractionExecutionWorkflow(
            extraction_store_context,
            extraction_graph,
            runtime,
            settings.llm.retry.deadline_seconds,
            heartbeat_scheduler=heartbeat_scheduler,
            clarification_store_context=clarification_store_context,
        )

    extraction_worker: CompositeDependencySource = provide(ExtractionWorker, scope=Scope.APP)
