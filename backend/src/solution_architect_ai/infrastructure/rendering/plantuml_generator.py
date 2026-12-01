from typing import Literal
from uuid import UUID

from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramManifest,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramArtifact,
    DiagramSourceIdentity,
    GeneratedDiagram,
)
from solution_architect_ai.application.protocols.outbound.diagram_protocols import DiagramRenderer
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.infrastructure.rendering.plantuml_projection import project_diagram
from solution_architect_ai.infrastructure.rendering.svg_sanitization import sanitize_svg


class PlantUMLGenerator:
    def __init__(self, diagram_renderer: DiagramRenderer) -> None:
        self.diagram_renderer: DiagramRenderer = diagram_renderer

    async def generate(
        self,
        model: ArchitectureModel,
        view_id: UUID,
        source_identity: DiagramSourceIdentity,
        profile: Literal["light-v1"],
    ) -> GeneratedDiagram:
        projection: PlantUMLProjection = project_diagram(model, view_id, profile, source_identity)
        provenance: str = f"task={source_identity.task_id}; view={view_id}; profile={profile}; model_digest={source_identity.model_digest}; revision={source_identity.revision_label}"
        svg: str = sanitize_svg(
            await self.diagram_renderer.render(projection.puml), provenance=provenance
        )
        return GeneratedDiagram(
            manifest=DiagramManifest(
                view_id=projection.view_id,
                view_name=projection.view_name,
                profile=projection.profile,
                nodes=projection.nodes,
                edges=projection.edges,
            ),
            source_document=DiagramArtifact(
                "puml", "text/plain; charset=utf-8", projection.puml.encode()
            ),
            preview=DiagramArtifact("svg", "image/svg+xml", svg.encode()),
        )
