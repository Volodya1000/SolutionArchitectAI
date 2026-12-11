from uuid import UUID

from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignAliasPrefix,
)
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    Relationship,
    View,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)

type CatalogRecord = (
    Requirement | ArchitectureRule | ArchitectureObject | Decision | Relationship | View
)


def _object_facts(value: ArchitectureObject) -> tuple[str, tuple[str, ...]]:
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


def _referenced_pins(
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
            aliases.append(_record_alias(model, f"{prefix}{index}", kind, value))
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


def _record_alias(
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
        text, roles = _object_facts(value)
        return DesignAlias(
            alias, ref, text, _referenced_pins(model, value.provenance.source_ids), roles
        )
    if isinstance(value, Decision):
        return DesignAlias(
            alias,
            ref,
            f"status: {value.status.value}\n{value.proposal}\n{value.alternative}",
            _referenced_pins(model, value.provenance.source_ids),
        )
    if isinstance(value, Relationship):
        return DesignAlias(
            alias,
            ref,
            f"{value.name}\n" + "\n".join(value.provenance.basis),
            _referenced_pins(model, value.provenance.source_ids),
        )
    return DesignAlias(alias, ref, f"{value.name}\n{value.viewpoint}")
