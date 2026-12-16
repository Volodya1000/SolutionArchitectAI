from dataclasses import dataclass, replace
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import Field, JsonValue, TypeAdapter

from solution_architect_ai.application.internal.architecture.design.approved_requirement import (
    ApprovedRequirement,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
    canonical_json,
    canonical_payload,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    PreviousProposal,
    ProposalSketchContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision


@dataclass(frozen=True)
# Frozen manifest keeps the compatible per-scope subject pins explicit.
class DesignContextManifest:  # pylint: disable=too-many-instance-attributes
    context_version: Literal[
        "design-context-1",
        "design-context-revision-1",
        "design-context-data-1",
        "design-context-interactions-1",
    ]
    request_text: str
    feedback: str | None
    requirement_ref: EntityRevision
    view_id: UUID
    model: dict[str, JsonValue]
    aliases: tuple[DesignAlias, ...]
    coverage: tuple[str, ...]
    design_scope: Annotated[
        Literal["component_responsibility", "data_flows", "interactions"],
        Field(exclude_if=lambda value: value == "component_responsibility"),
    ] = "component_responsibility"
    data_subject_id: Annotated[UUID | None, Field(exclude_if=lambda value: value is None)] = None
    interaction_subject_id: Annotated[
        UUID | None, Field(exclude_if=lambda value: value is None)
    ] = None
    previous_proposal: Annotated[
        PreviousProposal | None, Field(exclude_if=lambda value: value is None)
    ] = None
    discussion: Annotated[
        ApprovedRequirement | None, Field(exclude_if=lambda value: value is None)
    ] = None
    source_sketch: Annotated[
        ProposalSketchContext | None, Field(exclude_if=lambda value: value is None)
    ] = None


MANIFEST_ADAPTER: Final[TypeAdapter[DesignContextManifest]] = TypeAdapter(DesignContextManifest)


def manifest_aliases(
    aliases: tuple[DesignAlias, ...],
    scope: Literal["component_responsibility", "data_flows", "interactions"],
) -> tuple[DesignAlias, ...]:
    if scope == "component_responsibility":
        return aliases
    return tuple(
        replace(
            alias,
            pins=(),
            source_ids=tuple(pin.id for pin in alias.pins),
        )
        for alias in aliases
    )


def serialize_manifest(manifest: DesignContextManifest) -> str:
    encoded: str = canonical_payload(manifest, MANIFEST_ADAPTER)
    if manifest.design_scope != "interactions":
        return encoded
    payload: JsonValue = JSON_ADAPTER.validate_json(encoded)
    if not isinstance(payload, dict):
        raise ValueError("A design manifest must remain an object")
    aliases: JsonValue = payload.get("aliases")
    if isinstance(aliases, list):
        payload["aliases"] = [
            {key: value for key, value in alias.items() if value is not None and value != []}
            for alias in aliases
            if isinstance(alias, dict)
        ]
    return canonical_json(payload)
