from uuid import UUID

from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)


class DesignReferenceResolver:
    """Indexes one frozen validation context; first occurrence matches linear lookup.

    Malformed relationship aliases intentionally keep the previous StopIteration
    behavior. Object references retain their field-specific correction diagnostics.
    """

    def __init__(self, context: DesignContext) -> None:
        self.context: DesignContext = context
        self._aliases: dict[str, DesignAlias] = {}
        self._objects: dict[UUID, ArchitectureObject] = {}
        self._relationships: dict[UUID, Relationship] = {}
        for alias in context.aliases:
            self._aliases.setdefault(alias.alias, alias)
        for component in context.model.objects:
            self._objects.setdefault(component.id, component)
        for relationship in context.model.relationships:
            self._relationships.setdefault(relationship.id, relationship)

    def _relationship(self, identifier: UUID) -> Relationship:
        value: Relationship | None = self._relationships.get(identifier)
        if value is None:
            raise StopIteration
        return value

    def resolve_alias(self, alias: str, kind: SubjectKind | None = None) -> DesignAlias:
        value: DesignAlias | None = self._aliases.get(alias)
        if value is None or (kind is not None and value.ref.kind != kind):
            raise EvidenceValidationFailure(
                "ref", "unknown_or_wrong_kind_ref", rule="unknown_or_wrong_kind_ref"
            )
        return value

    def resolve_object(
        self,
        alias: str,
        *,
        field: str = "ref",
        object_kind: ObjectKind | None = None,
    ) -> ArchitectureObject:
        binding: DesignAlias | None = self._aliases.get(alias)
        expected: str = f"object.{object_kind}" if object_kind is not None else "object"
        if binding is None:
            raise EvidenceValidationFailure(
                field,
                f"alias={alias} actual=missing expected={expected}; unknown_ref",
                rule="unknown_ref",
            )
        if binding.ref.kind != SubjectKind.OBJECT:
            raise EvidenceValidationFailure(
                field,
                f"alias={alias} actual={binding.ref.kind} expected={expected}; wrong_kind_ref",
                rule="wrong_kind_ref",
            )
        component: ArchitectureObject | None = self._objects.get(binding.ref.id)
        if component is None:
            raise EvidenceValidationFailure(
                field,
                f"alias={alias} actual=missing_object expected={expected}; unknown_ref",
                rule="unknown_ref",
            )
        if object_kind is not None and component.kind != object_kind:
            raise EvidenceValidationFailure(
                field,
                f"alias={alias} actual=object.{component.kind} expected={expected}; wrong_kind_ref",
                rule="wrong_kind_ref",
            )
        return component

    def active_object(self, ref: str, field: str) -> ArchitectureObject:
        value: ArchitectureObject = self.resolve_object(ref, field=field)
        if value.kind in {ObjectKind.DATA, ObjectKind.INTERFACE}:
            raise EvidenceValidationFailure(field, "expected_active_object")
        return value

    def resolve_flow(self, ref: str) -> Relationship:
        alias: DesignAlias = self.resolve_alias(ref, SubjectKind.RELATIONSHIP)
        value: Relationship = self._relationship(alias.ref.id)
        if value.kind != RelationshipKind.DATA_FLOW:
            raise EvidenceValidationFailure("existing_ref", "expected_data_flow")
        return value

    def resolve_interaction(self, ref: str) -> Relationship:
        identifier: UUID = self.resolve_alias(ref, SubjectKind.RELATIONSHIP).ref.id
        value: Relationship = self._relationship(identifier)
        if value.kind != RelationshipKind.INTERACTION:
            raise EvidenceValidationFailure("operations.existing_ref", "expected_interaction")
        return value


class OperationReferenceRegistry:
    """Track local identities and updates within one candidate validation."""

    def __init__(self) -> None:
        self._keys: set[str] = set()
        self._existing: set[str] = set()

    @property
    def existing_refs(self) -> frozenset[str]:
        return frozenset(self._existing)

    def claim_reference(self, local_key: str, existing_ref: str | None) -> None:
        if local_key in self._keys:
            raise EvidenceValidationFailure("operations.local_key", "duplicate_local_key")
        self._keys.add(local_key)
        if existing_ref is not None:
            if existing_ref in self._existing:
                raise EvidenceValidationFailure("operations.existing_ref", "duplicate_update")
            self._existing.add(existing_ref)
