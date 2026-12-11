from typing import Protocol

from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchGraph,
    SketchKind,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    GeneratedSketch,
    SketchGenerationContext,
)


class SketchGenerationAgent(Protocol):
    async def generate_sketch(
        self,
        context: SketchGenerationContext,
        kind: SketchKind,
        instruction: str,
        previous_graph: SketchGraph | None = None,
    ) -> SketchGraph: ...


class SketchDiagramRenderer(Protocol):
    async def render(self, graph: SketchGraph) -> GeneratedSketch: ...
