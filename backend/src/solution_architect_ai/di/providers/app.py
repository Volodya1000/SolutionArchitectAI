import json
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from hashlib import sha256

import httpx
from dishka import Provider, Scope, alias, from_context, provide
from dishka.dependency_source import CompositeDependencySource
from langchain_openai import ChatOpenAI
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts import chat_prompts, discussion_prompt
from solution_architect_ai.application.internal.prompts.discussion_prompt import (
    PROMPT_VERSION as DISCUSSION_PROMPT_VERSION,
)
from solution_architect_ai.application.internal.workflows.chat.chat_generation import (
    ChatGenerationWorkflow,
)
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.chat_protocols import (
    LLM,
    ChatStore,
    ResourceProbe,
    TokenCounter,
)
from solution_architect_ai.application.protocols.outbound.discussion_protocols import (
    DiscussionContext,
)
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetryExecutor
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    ResponseDecoder,
)
from solution_architect_ai.application.protocols.outbound.transaction_protocols import (
    TransactionRunner,
)
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.database import database_url
from solution_architect_ai.di.model_profiles import generation_profile
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.health import LocalResourceProbe
from solution_architect_ai.infrastructure.llm.chat import LangChainLLM
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.infrastructure.resilience.transaction_retry import SqlTransactionRunner
from solution_architect_ai.infrastructure.workers.chat_worker import RunWorker
from solution_architect_ai.persistence.store import SqlAlchemyStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext


@asynccontextmanager
async def discovery_client() -> AsyncGenerator[httpx.AsyncClient]:
    # Never share cookies or proxy settings between user-specified providers.
    async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False) as client:
        yield client


class AppProvider(Provider):
    settings: CompositeDependencySource = from_context(Settings, scope=Scope.APP)

    @provide(scope=Scope.APP)
    async def engine(self, settings: Settings) -> AsyncGenerator[AsyncEngine]:
        engine: AsyncEngine = create_async_engine(
            database_url(settings),
            pool_pre_ping=True,
            connect_args={"connect_timeout": 3},
            pool_size=5,
            max_overflow=2,
            pool_timeout=3,
        )
        try:
            yield engine
        finally:
            await engine.dispose()

    @provide(scope=Scope.APP)
    def database_sessions(self, engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
        return async_sessionmaker[AsyncSession](engine, expire_on_commit=False)

    @provide(scope=Scope.APP)
    def chat_store_context(
        self, database_sessions: async_sessionmaker[AsyncSession]
    ) -> StoreContext[ChatStore]:
        return SqlAlchemyStoreContext(database_sessions, SqlAlchemyStore)

    @provide(scope=Scope.APP)
    async def llm_http_clients(self, settings: Settings) -> AsyncGenerator[LLMHttpClients]:
        stack: AsyncExitStack
        async with AsyncExitStack() as stack:
            sync_client: httpx.Client = stack.enter_context(
                httpx.Client(trust_env=settings.llm.trust_env)
            )
            client: httpx.AsyncClient = await stack.enter_async_context(
                httpx.AsyncClient(trust_env=settings.llm.trust_env)
            )
            yield LLMHttpClients(sync_client, client)

    @provide(scope=Scope.APP)
    def llm(self, settings: Settings, clients: LLMHttpClients) -> LLM:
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
            streaming=True,
            stream_usage=False,
        )
        return LangChainLLM(model)

    @provide(scope=Scope.APP)
    def chat_token_counter(self, settings: Settings) -> TokenCounter:
        return LangChainTokenCounter(
            settings.llm.approximate_chars_per_token, encoding_name=settings.llm.tokenizer_encoding
        )

    @provide(scope=Scope.APP)
    def chat_generation_workflow(
        self,
        *,
        chat_store_context: StoreContext[ChatStore],
        llm: LLM,
        settings: Settings,
        chat_token_counter: TokenCounter,
        runtime: GenerationRuntime,
        discussion_context: DiscussionContext | None,
    ) -> ChatGenerationWorkflow:
        profile: LLMSettings = settings.llm
        generation_policy: GenerationPolicy = GenerationPolicy(
            concurrency=profile.concurrency,
            deadline=profile.retry.deadline_seconds,
            retries=profile.retry.network_retries,
            requests=profile.retry.max_total_requests,
            backoff=profile.retry.backoff_initial,
            input_budget=generation_profile(profile).input_budget,
            backoff_max=profile.retry.backoff_max,
            jitter=profile.retry.jitter,
        )
        if chat_token_counter.count([]) >= generation_policy.input_budget:
            raise ValueError("output limit leaves no input budget for the system prompt")
        return ChatGenerationWorkflow(
            chat_store_context,
            llm,
            generation_policy,
            chat_token_counter,
            runtime,
            discussion_context=discussion_context,
        )

    chat_capacity: CompositeDependencySource = alias(GenerationCapacity, provides=CapacityGate)
    generation_runtime: CompositeDependencySource = provide(GenerationRuntime, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def optional_discussion_context(self) -> DiscussionContext | None:
        return None

    chat_worker: CompositeDependencySource = provide(RunWorker, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def capacity(self, settings: Settings) -> GenerationCapacity:
        return GenerationCapacity(settings.llm.concurrency)

    transaction_runner: CompositeDependencySource = provide(
        SqlTransactionRunner, provides=TransactionRunner, scope=Scope.APP
    )

    @provide(scope=Scope.APP)
    def chat_service(
        self,
        chat_store_context: StoreContext[ChatStore],
        settings: Settings,
        resource_probe: ResourceProbe,
        llm: LLM,
    ) -> ChatService:
        profile: dict[str, object] = settings.llm.model_dump(mode="json", exclude={"api_key"})
        profile["discussion_prompt_version"] = DISCUSSION_PROMPT_VERSION
        profile["chat_prompt_version"] = chat_prompts.PROMPT_VERSION
        profile["memory_version"] = chat_prompts.MEMORY_VERSION
        profile["instructions"] = [
            chat_prompts.SYSTEM_PROMPT,
            discussion_prompt.INSTRUCTIONS,
            chat_prompts.MEMORY_INSTRUCTIONS,
        ]
        config_digest: str = sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
        return ChatService(
            chat_store_context, settings.llm.model, config_digest, resource_probe, llm
        )

    @provide(scope=Scope.APP)
    def resource_probe(self, settings: Settings) -> ResourceProbe:
        return LocalResourceProbe((settings.git.root, settings.storage.root))

    @provide(scope=Scope.APP)
    def retry_executor(self) -> RetryExecutor:
        return TenacityRetryExecutor()

    technical_execution: CompositeDependencySource = provide(
        AsyncioTechnicalExecution, provides=TechnicalExecution, scope=Scope.APP
    )

    response_decoder: CompositeDependencySource = provide(
        PydanticResponseDecoder, provides=ResponseDecoder, scope=Scope.APP
    )
