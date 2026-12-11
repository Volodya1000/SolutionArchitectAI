from typing import Final, Literal
from uuid import UUID

from solution_architect_ai.application.internal.architecture.data.data_context import (
    data_model_input,
)
from solution_architect_ai.application.internal.architecture.design.design_aliases import (
    build_aliases,
)
from solution_architect_ai.application.internal.architecture.design.design_analysis_context import (
    analysis_aliases,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    DesignContextManifest,
    manifest_aliases,
    serialize_manifest,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    validate_context_selection,
)
from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    digest_text,
    model_payload,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_model_context import (
    interaction_aliases,
    interaction_model_input,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
)

COVERAGE: Final[tuple[str, ...]] = (
    "Complete frozen object, relationship, requirement, rule and decision catalog.",
    "Selected named view and all frozen view memberships; no external catalog search.",
    "Source bytes and accepted-analysis membership are verified by the calling service.",
    "Free-text mandatory rules require architect semantic review; no inferred object roles.",
    "Legacy source metadata is not verified evidence; historical answers and assumptions retain status.",
)


def build_context(
    model: ArchitectureModel,
    requirement_ref: EntityRevision,
    view_id: UUID,
    request_text: str,
    feedback: str | None = None,
    design_scope: Literal[
        "component_responsibility", "data_flows", "interactions"
    ] = "component_responsibility",
) -> DesignContext:
    validate_context_selection(model, requirement_ref, view_id, request_text, feedback)
    aliases: tuple[DesignAlias, ...] = (
        *build_aliases(model),
        *analysis_aliases(model, requirement_ref),
    )
    manifest: DesignContextManifest = DesignContextManifest(
        "design-context-interactions-1"
        if design_scope == "interactions"
        else "design-context-data-1"
        if design_scope == "data_flows"
        else "design-context-1",
        request_text,
        feedback,
        requirement_ref,
        view_id,
        interaction_model_input(model, aliases)
        if design_scope == "interactions"
        else data_model_input(model)
        if design_scope == "data_flows"
        else model_payload(model),
        manifest_aliases(
            interaction_aliases(model, aliases) if design_scope == "interactions" else aliases,
            design_scope,
        ),
        _interaction_coverage() if design_scope == "interactions" else COVERAGE,
        design_scope=design_scope,
    )
    manifest_json: str = serialize_manifest(manifest)
    return DesignContext(
        model,
        requirement_ref,
        view_id,
        request_text,
        feedback,
        aliases,
        manifest_json,
        digest_text(manifest_json),
        COVERAGE,
        design_scope=design_scope,
    )


def _interaction_coverage() -> tuple[str, ...]:
    return (
        "Complete frozen catalogue and view memberships; source bytes and accepted analysis verified by caller.",
        "No external assets or inferred roles. Untyped rule scope and legacy evidence require architect review; historical answers keep status.",
    )
