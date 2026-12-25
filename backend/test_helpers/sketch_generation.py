from collections import deque
from typing import Final
from uuid import UUID, uuid5

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.sketch_generation_agent import (
    SketchGenerationAgent,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchEvidence,
    SketchKind,
    SketchNode,
    SketchNodeKind,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    SketchGenerationContext,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

NAMESPACE: Final[UUID] = UUID("4703f2dd-0e5a-44c6-b55f-ccac39756204")


SOURCE_TEXT: Final[str] = "Система Север передаёт складские остатки системе Юг каждый час по HTTPS."


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) for message in messages)


class ScriptedModel:
    def __init__(self, responses: list[str | StructuredGenerationFailure]) -> None:
        self.responses: deque[str | StructuredGenerationFailure] = deque(responses)
        self.requests: list[StructuredRequest] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        response: str | StructuredGenerationFailure = self.responses.popleft()
        if isinstance(response, StructuredGenerationFailure):
            raise response
        return StructuredResponse(text=response, finish_reason="stop")


def context_fixture(text: str = SOURCE_TEXT) -> SketchGenerationContext:
    return SketchGenerationContext(
        task_id=NAMESPACE,
        source=DraftDiagramSource(version=1, digest="a" * 64),
        revision_label="Черновик 1",
        model_digest="a" * 64,
        model=ArchitectureModel(workspace_id=NAMESPACE, name="Склад"),
        source_fragments=(
            ContextFragment(
                file_id=uuid5(NAMESPACE, "document"),
                version_id=uuid5(NAMESPACE, "version"),
                sha256="b" * 64,
                fragment_id=uuid5(NAMESPACE, "fragment"),
                locator=SourceLocator(LocatorKind.PAGE, 2, 2),
                text=text,
                offset=0,
            ),
        ),
    )


def response_fixture() -> SketchResponse:
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote=SOURCE_TEXT),)
    return SketchResponse(
        kind=SketchKind.DATA_FLOW,
        title="Передача складских остатков",
        nodes=(
            SketchNode(
                id="north",
                kind=SketchNodeKind.SYSTEM,
                label="Север",
                description="Источник остатков",
                evidence=evidence,
            ),
            SketchNode(
                id="south",
                kind=SketchNodeKind.SYSTEM,
                label="Юг",
                description="Получатель остатков",
                evidence=evidence,
            ),
        ),
        edges=(
            SketchEdge(
                id="stock_transfer",
                source="north",
                target="south",
                kind=SketchEdgeKind.FLOW,
                label="Складские остатки",
                data="Остатки",
                frequency="Каждый час",
                protocol="HTTPS",
                evidence=evidence,
            ),
        ),
        notes=(),
    )


def agent_fixture(
    model: ScriptedModel, window: int = 50000, limits: SketchGenerationPolicy | None = None
) -> SketchGenerationAgent:
    policy: GenerationPolicy = GenerationPolicy(1, 10, 1, 2, 0, window, backoff_max=0, jitter=0)
    return SketchGenerationAgent(
        StructuredOutputGenerator(
            model,
            policy,
            CharacterCounter(),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        ),
        ModelProfile("fake", StructuredMode.JSON_TEXT, window, 2000),
        limits or SketchGenerationPolicy(2, 10, 5, 1, 2),
    )
