from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design.approved_requirement import (
    approved_requirement,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
    serialize_manifest,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    digest_text,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.models.inbound.discussion_basis import DiscussionBasis
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ObjectKind,
    RelationshipKind,
)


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


def attach_discussion(context: DesignContext, basis: DiscussionBasis) -> DesignContext:
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(context.manifest_json)
    encoded: str = serialize_manifest(replace(manifest, discussion=approved_requirement(basis)))
    return replace(
        context, discussion=basis, manifest_json=encoded, input_digest=digest_text(encoded)
    )
