from dataclasses import dataclass

from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.sketch_protocols import (
    SketchDiagramRenderer,
    SketchGenerationAgent,
)


@dataclass(frozen=True)
class SketchRuntime:
    agent: SketchGenerationAgent
    renderer: SketchDiagramRenderer
    capacity: CapacityGate
