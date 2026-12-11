from dataclasses import dataclass, replace
from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import Field, JsonValue, TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.data_context import data_model_input
from solution_architect_ai.application.internal.architecture.design_analysis_context import (
    analysis_aliases,
)
from solution_architect_ai.application.internal.architecture.design_serialization import (
    JSON_ADAPTER,
    canonical_json,
    canonical_payload,
    digest_text,
    model_payload,
)
from solution_architect_ai.application.internal.architecture.interaction_context import (
    interaction_aliases,
    interaction_model_input,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignAliasPrefix,
    DesignContext,
    PreviousProposal,
    ProposalSketchContext,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)

COVERAGE: Final[tuple[str, ...]] = (
    "Complete frozen object, relationship, requirement, rule and decision catalog.",
    "Selected named view and all frozen view memberships; no external catalog search.",
    "Source bytes and accepted-analysis membership are verified by the calling service.",
    "Free-text mandatory rules require architect semantic review; no inferred object roles.",
    "Legacy source metadata is not verified evidence; historical answers and assumptions retain status.",
)
type CatalogRecord = (
    Requirement | ArchitectureRule | ArchitectureObject | Decision | Relationship | View
)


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
    source_sketch: Annotated[
        ProposalSketchContext | None, Field(exclude_if=lambda value: value is None)
    ] = None


MANIFEST_ADAPTER: Final[TypeAdapter[DesignContextManifest]] = TypeAdapter(DesignContextManifest)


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
        interaction_coverage() if design_scope == "interactions" else COVERAGE,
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


def object_facts(value: ArchitectureObject) -> tuple[str, tuple[str, ...]]:
    """Only declared attributes and provenance are facts; names never imply a role."""
    facts: list[str] = [f"name: {value.name}", f"kind: {value.kind.value}"]
    roles: list[str] = []
    attribute: Attribute
    for attribute in sorted(value.attributes, key=lambda item: item.name):
        facts.append(f"{attribute.name}: {attribute.value}")
        if attribute.name in {"role", "roles"}:
            if isinstance(attribute.value, str):
                roles.append(attribute.value)
            elif isinstance(attribute.value, tuple):
                roles.extend(attribute.value)
    facts.extend(value.provenance.basis)
    return "\n".join(facts), tuple(sorted(set(roles)))


def referenced_pins(
    model: ArchitectureModel, source_ids: tuple[UUID, ...]
) -> tuple[SourcePin, ...]:
    return tuple(
        sorted(
            (pin for pin in model.sources if isinstance(pin, SourcePin) and pin.id in source_ids),
            key=lambda pin: str(pin.id),
        )
    )


def build_aliases(model: ArchitectureModel) -> tuple[DesignAlias, ...]:
    aliases: list[DesignAlias] = []
    groups: tuple[tuple[DesignAliasPrefix, SubjectKind, tuple[CatalogRecord, ...]], ...] = (
        (DesignAliasPrefix.REQUIREMENT, SubjectKind.REQUIREMENT, model.requirements),
        (DesignAliasPrefix.RULE, SubjectKind.RULE, model.rules),
        (DesignAliasPrefix.OBJECT, SubjectKind.OBJECT, model.objects),
        (DesignAliasPrefix.DECISION, SubjectKind.DECISION, model.decisions),
        (DesignAliasPrefix.RELATIONSHIP, SubjectKind.RELATIONSHIP, model.relationships),
        (DesignAliasPrefix.VIEW, SubjectKind.VIEW, model.views),
    )
    prefix: DesignAliasPrefix
    kind: SubjectKind
    values: tuple[CatalogRecord, ...]
    index: int
    value: CatalogRecord
    for prefix, kind, values in groups:
        for index, value in enumerate(sorted(values, key=lambda item: str(item.id)), 1):
            aliases.append(record_alias(model, f"{prefix}{index}", kind, value))
    pin: SourcePin
    for index, pin in enumerate(
        sorted(
            (source for source in model.sources if isinstance(source, SourcePin)),
            key=lambda source: str(source.id),
        ),
        1,
    ):
        aliases.append(
            DesignAlias(
                f"{DesignAliasPrefix.SOURCE}{index}",
                SubjectRef(SubjectKind.SOURCE, pin.id),
                pin.quote or "Legacy source without verifiable fragment",
                (pin,),
            )
        )
    return tuple(aliases)


def record_alias(
    model: ArchitectureModel,
    alias: str,
    kind: SubjectKind,
    value: CatalogRecord,
) -> DesignAlias:
    revision: int = value.revision if not isinstance(value, View) else 1
    ref: SubjectRef = SubjectRef(kind, value.id, revision)
    if isinstance(value, Requirement):
        return DesignAlias(
            alias, ref, f"{value.original_text}\n{value.normalized_text}", value.evidence
        )
    if isinstance(value, ArchitectureRule):
        exceptions: str = "\n".join(item.text for item in value.exceptions)
        return DesignAlias(
            alias, ref, f"{value.text}\n{value.summary}\n{exceptions}", value.evidence
        )
    if isinstance(value, ArchitectureObject):
        text: str
        roles: tuple[str, ...]
        text, roles = object_facts(value)
        return DesignAlias(
            alias, ref, text, referenced_pins(model, value.provenance.source_ids), roles
        )
    if isinstance(value, Decision):
        return DesignAlias(
            alias,
            ref,
            f"status: {value.status.value}\n{value.proposal}\n{value.alternative}",
            referenced_pins(model, value.provenance.source_ids),
        )
    if isinstance(value, Relationship):
        return DesignAlias(
            alias,
            ref,
            f"{value.name}\n" + "\n".join(value.provenance.basis),
            referenced_pins(model, value.provenance.source_ids),
        )
    return DesignAlias(alias, ref, f"{value.name}\n{value.viewpoint}")


def focus_data_subject(context: DesignContext, identifier: UUID | None) -> DesignContext:
    if identifier is None:
        return context
    if context.design_scope != "data_flows" or not (
        any(
            item.id == identifier and item.kind == ObjectKind.DATA for item in context.model.objects
        )
        or any(
            item.id == identifier and item.kind == RelationshipKind.DATA_FLOW
            for item in context.model.relationships
        )
    ):
        raise ArchitectureFailure(
            "data_subject_missing", "Выбранные данные или поток отсутствуют в закреплённой версии"
        )
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(context.manifest_json)
    manifest = replace(manifest, data_subject_id=identifier)
    encoded: str = serialize_manifest(manifest)
    return replace(
        context,
        data_subject_id=identifier,
        manifest_json=encoded,
        input_digest=digest_text(encoded),
    )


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


def validate_context_selection(
    model: ArchitectureModel,
    requirement_ref: EntityRevision,
    view_id: UUID,
    request_text: str,
    feedback: str | None,
) -> None:
    if not request_text.strip() or len(request_text) > 8000:
        raise ValueError("request_text must contain 1 to 8000 characters")
    if feedback is not None and (not feedback.strip() or len(feedback) > 4000):
        raise ValueError("feedback must contain 1 to 4000 characters")
    if not any(
        EntityRevision(item.id, item.revision) == requirement_ref for item in model.requirements
    ):
        raise ValueError("Selected requirement revision is not in the frozen model")
    if not any(item.id == view_id and item.name.strip() for item in model.views):
        raise ValueError("Selected named view is not in the frozen model")


def focus_interaction_subject(context: DesignContext, identifier: UUID | None) -> DesignContext:
    if identifier is None:
        return context
    if context.design_scope != "interactions" or not (
        any(
            item.id == identifier and item.kind == ObjectKind.INTERFACE
            for item in context.model.objects
        )
        or any(
            item.id == identifier and item.kind == RelationshipKind.INTERACTION
            for item in context.model.relationships
        )
    ):
        raise ArchitectureFailure(
            "interaction_subject_missing",
            "Выбранный интерфейс или вызов отсутствует в закреплённой версии",
        )
    manifest: DesignContextManifest = replace(
        MANIFEST_ADAPTER.validate_json(context.manifest_json), interaction_subject_id=identifier
    )
    encoded: str = serialize_manifest(manifest)
    return replace(
        context,
        interaction_subject_id=identifier,
        manifest_json=encoded,
        input_digest=digest_text(encoded),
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


def interaction_coverage() -> tuple[str, ...]:
    return (
        "Complete frozen catalogue and view memberships; source bytes and accepted analysis verified by caller.",
        "No external assets or inferred roles. Untyped rule scope and legacy evidence require architect review; historical answers keep status.",
    )
