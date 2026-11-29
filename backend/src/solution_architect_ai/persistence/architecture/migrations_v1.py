from dataclasses import replace
from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from solution_architect_ai.domain.architecture.common import (
    Approval,
    ApprovalStatus,
    Quality,
    QualityStatus,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    Relationship,
    Source,
    View,
    ViewFolder,
)


class LegacyModelDocument(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: str
    workspace_id: UUID
    name: str
    objects: tuple[ArchitectureObject, ...]
    relationships: tuple[Relationship, ...]
    sources: tuple[Source, ...]
    decisions: tuple[Decision, ...]
    folders: tuple[ViewFolder, ...]
    views: tuple[View, ...]
    selected_object_ids: tuple[UUID, ...]
    tree_order: tuple[UUID, ...]

    @field_validator("objects", "relationships", "decisions", mode="before")
    @classmethod
    def translate_requested_approvals(cls, records: object) -> object:
        if not isinstance(records, (list, tuple)):
            return records
        return tuple(translate_requested_approval(record) for record in records)


def translate_requested_approval(record: object) -> object:
    if not isinstance(record, dict):
        return record
    approval: object = record.get("approval")
    if not isinstance(approval, dict) or approval.get("status") != "requested":
        return record
    migrated_approval: dict[object, object] = dict(approval)
    migrated_approval["status"] = "pending"
    migrated_record: dict[object, object] = dict(record)
    migrated_record["approval"] = migrated_approval
    return migrated_record


def legacy_approval(approval: Approval) -> Approval:
    status: ApprovalStatus = approval.status
    if status == ApprovalStatus.APPROVED:
        status = ApprovalStatus.STALE
    return replace(approval, status=status, input_digest=None)


def legacy_quality(quality: Quality) -> Quality:
    return replace(quality, status=QualityStatus.NEEDS_REVIEW, check_ids=(), input_digest=None)


class LegacyPlatformError(ValueError):
    pass


def legacy_platform_attribute(attribute: Attribute) -> UUID:
    if not isinstance(attribute.value, str):
        raise LegacyPlatformError("Legacy platform_id attribute must contain a UUID")
    try:
        return UUID(attribute.value)
    except ValueError as error:
        raise LegacyPlatformError("Legacy platform_id attribute must contain a UUID") from error


def legacy_platform_id(item: ArchitectureObject) -> UUID | None:
    platform_ids: set[UUID] = {
        legacy_platform_attribute(attribute)
        for attribute in item.attributes
        if attribute.name == "platform_id"
    }
    if item.platform_id is not None:
        platform_ids.add(item.platform_id)
    if len(platform_ids) > 1:
        raise LegacyPlatformError("Legacy platform_id attributes disagree")
    return next(iter(platform_ids), None)


def legacy_object(item: ArchitectureObject) -> ArchitectureObject:
    return replace(
        item,
        platform_id=legacy_platform_id(item),
        approval=legacy_approval(item.approval),
        quality=legacy_quality(item.quality),
    )


def migrate_v1_document(document: LegacyModelDocument) -> ArchitectureModel:
    return ArchitectureModel(
        workspace_id=document.workspace_id,
        name=document.name,
        objects=tuple(legacy_object(item) for item in document.objects),
        relationships=tuple(
            replace(
                item, approval=legacy_approval(item.approval), quality=legacy_quality(item.quality)
            )
            for item in document.relationships
        ),
        sources=document.sources,
        decisions=tuple(
            replace(
                item,
                approval=legacy_approval(item.approval),
                migration_note="Legacy 1.0 did not record decision status; retained as proposed",
            )
            for item in document.decisions
        ),
        folders=document.folders,
        views=document.views,
        selected_object_ids=document.selected_object_ids,
        tree_order=document.tree_order,
    )
