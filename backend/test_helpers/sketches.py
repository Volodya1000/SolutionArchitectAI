from uuid import UUID

from dishka import Scope, provide

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchEvidence,
    SketchGraph,
    SketchKind,
    SketchNode,
    SketchNodeKind,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    GeneratedSketch,
    SketchGenerationContext,
)
from solution_architect_ai.application.protocols.outbound.sketch_protocols import (
    SketchDiagramRenderer,
    SketchGenerationAgent,
)
from solution_architect_ai.di.providers.sketches import SketchProvider
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
)


def sketch_model(workspace_id: UUID) -> ArchitectureModel:
    return ArchitectureModel(
        workspace_id,
        "Sketch persistence boundary",
        objects=(
            ArchitectureObject(
                UUID(int=11), "Source A", ObjectKind.SYSTEM, Provenance("manual", "Architect")
            ),
            ArchitectureObject(
                UUID(int=12), "Target B", ObjectKind.SYSTEM, Provenance("manual", "Architect")
            ),
        ),
    )


def sketch_graph(kind: SketchKind, title: str = "First artifact") -> SketchGraph:
    evidence: tuple[SketchEvidence, ...] = (
        SketchEvidence(ref="S1", quote="Source A sends records to Target B"),
    )
    return SketchGraph(
        kind=kind,
        title=title,
        nodes=(
            SketchNode(
                id="source",
                kind=SketchNodeKind.SYSTEM,
                label="Source A",
                description="Source system",
                existing_object_id=UUID(int=11),
                evidence=evidence,
            ),
            SketchNode(
                id="target",
                kind=SketchNodeKind.SYSTEM,
                label="Target B",
                description="Receiving system",
                existing_object_id=UUID(int=12),
                evidence=evidence,
            ),
        ),
        edges=(
            SketchEdge(
                id="records",
                source="source",
                target="target",
                kind=SketchEdgeKind.FLOW,
                label="Records",
                data="records",
                evidence=evidence,
            ),
        ),
        sources=(
            SketchSource(
                ref="S1",
                text="Source A sends records to Target B",
                subject=SubjectRef(SubjectKind.OBJECT, UUID(int=11)),
            ),
        ),
    )


class ScriptedSketchAgent:
    def __init__(self) -> None:
        self.contexts: list[SketchGenerationContext] = []
        self.parents: list[SketchGraph | None] = []
        self.fail: bool = False

    async def generate_sketch(
        self,
        context: SketchGenerationContext,
        kind: SketchKind,
        instruction: str,
        previous_graph: SketchGraph | None = None,
    ) -> SketchGraph:
        self.contexts.append(context)
        self.parents.append(previous_graph)
        if self.fail:
            raise StructuredGenerationFailure(StructuredErrorCode.UNAVAILABLE)
        return sketch_graph(kind, instruction)


class ScriptedSketchRenderer:
    async def render(self, graph: SketchGraph) -> GeneratedSketch:
        return GeneratedSketch(
            puml=f"@startuml\ntitle {graph.title}\nsource --> target\n@enduml",
            svg=f'<svg xmlns="http://www.w3.org/2000/svg"><text>{graph.title}</text></svg>'.encode(),
        )


class ScriptedSketchProvider(SketchProvider):
    def __init__(self, agent: ScriptedSketchAgent) -> None:
        super().__init__()
        self.agent: ScriptedSketchAgent = agent

    @provide(scope=Scope.APP, override=True)
    def scripted_agent(self) -> SketchGenerationAgent:
        return self.agent

    @provide(scope=Scope.APP, override=True)
    def scripted_renderer(self) -> SketchDiagramRenderer:
        return ScriptedSketchRenderer()
