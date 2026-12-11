from dataclasses import replace
from uuid import UUID

import pytest

from backend.test_helpers.data_flows import data_record
from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureObject, ObjectKind


def test_indexes_preserve_first_match_for_invalid_duplicate_aliases_and_objects() -> None:
    _, _, context, _ = data_record()
    first: ArchitectureObject = context.model.objects[0]
    duplicate: ArchitectureObject = replace(first, name="Conflicting duplicate")
    alias: DesignAlias = DesignAlias("duplicate", SubjectRef(SubjectKind.OBJECT, first.id), "first")
    later: DesignAlias = replace(alias, ref=SubjectRef(SubjectKind.SOURCE, first.id))
    malformed: DesignContext = replace(
        context,
        aliases=(alias, later),
        model=replace(context.model, objects=(first, duplicate)),
    )
    references: DesignReferenceResolver = DesignReferenceResolver(malformed)

    assert references.resolve_alias("duplicate") is alias
    assert references.resolve_object("duplicate") is first


def test_dangling_object_keeps_field_specific_diagnostic() -> None:
    _, _, context, _ = data_record()
    alias: DesignAlias = DesignAlias(
        "dangling", SubjectRef(SubjectKind.OBJECT, UUID(int=1)), "unavailable"
    )
    references: DesignReferenceResolver = DesignReferenceResolver(
        replace(context, aliases=(alias,))
    )

    with pytest.raises(EvidenceValidationFailure) as failure:
        references.resolve_object("dangling", field="owner", object_kind=ObjectKind.SYSTEM)

    assert failure.value.field_path == "owner"
    assert (
        failure.value.reason
        == "alias=dangling actual=missing_object expected=object.system; unknown_ref"
    )


def test_dangling_relationship_keeps_stop_iteration_behavior() -> None:
    _, _, context, _ = data_record()
    alias: DesignAlias = DesignAlias(
        "dangling", SubjectRef(SubjectKind.RELATIONSHIP, UUID(int=1)), "unavailable"
    )
    references: DesignReferenceResolver = DesignReferenceResolver(
        replace(context, aliases=(alias,))
    )

    with pytest.raises(StopIteration):
        references.resolve_flow("dangling")
    with pytest.raises(StopIteration):
        references.resolve_interaction("dangling")
