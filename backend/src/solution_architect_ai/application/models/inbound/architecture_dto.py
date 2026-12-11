from datetime import datetime
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.domain.architecture import commands as domain_commands
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.operations import ProjectedNode
from solution_architect_ai.domain.architecture.validated_model import ValidatedArchitectureModel
from solution_architect_ai.domain.immutability import require_immutable


class ArchitectureDTO(DTO):
    model_config: ClassVar[ConfigDict] = ConfigDict(allow_inf_nan=False)


class ValidationView(ImmutableDTO):
    model_config: ClassVar[ConfigDict] = ConfigDict(allow_inf_nan=False)
    valid: bool
    scope: Literal["structure"] = "structure"
    issues: tuple[ValidationIssue, ...]
    architecture_rules: Literal["not_checked"] = "not_checked"

    @model_validator(mode="after")
    def consistent_issues(self) -> "ValidationView":
        if self.valid != (not self.issues):
            raise ValueError("Validation flag must agree with its issues")
        return self


class DraftView(ImmutableDTO):
    model_config: ClassVar[ConfigDict] = ConfigDict(allow_inf_nan=False)
    task_id: UUID
    version: int
    last_valid_version: int | None
    raw_json: str
    canonical_json: str | None
    model: ArchitectureModel | None
    validation: ValidationView
    author_id: UUID
    author_name: str
    created_at: datetime
    base_head: str | None = None

    @model_validator(mode="after")
    def immutable_snapshot(self) -> "DraftView":
        require_immutable(self.model)
        if self.validation.valid:
            if self.model is None:
                raise ValueError("A valid draft requires a restorable model")
            ValidatedArchitectureModel(self.model)
        return self


class ImportDraft(ArchitectureDTO):
    expected_version: Annotated[int, Field(ge=0)]
    model_json: Annotated[str, Field(max_length=2_000_000)]


class RenameObjectCommand(ArchitectureDTO):
    kind: Literal["rename_object"]
    object_id: UUID
    name: str

    def to_domain(self) -> domain_commands.RenameObject:
        return domain_commands.RenameObject(self.object_id, self.name)


class MoveNodeCommand(ArchitectureDTO):
    kind: Literal["move_view_node"]
    view_id: UUID
    node_id: UUID
    x: Annotated[float, Field(allow_inf_nan=False)]
    y: Annotated[float, Field(allow_inf_nan=False)]

    def to_domain(self) -> domain_commands.MoveViewNode:
        return domain_commands.MoveViewNode(self.view_id, self.node_id, self.x, self.y)


class PutObjectCommand(ArchitectureDTO):
    kind: Literal["put_object"]
    architecture_object: ArchitectureObject

    def to_domain(self) -> domain_commands.PutObject:
        return domain_commands.PutObject(self.architecture_object)


class PutRelationshipCommand(ArchitectureDTO):
    kind: Literal["put_relationship"]
    relationship: Relationship

    def to_domain(self) -> domain_commands.PutRelationship:
        return domain_commands.PutRelationship(self.relationship)


class SetRelationshipTargetCommand(ArchitectureDTO):
    kind: Literal["set_relationship_target"]
    relationship_id: UUID
    target_id: UUID

    def to_domain(self) -> domain_commands.SetRelationshipTarget:
        return domain_commands.SetRelationshipTarget(self.relationship_id, self.target_id)


class PutViewCommand(ArchitectureDTO):
    kind: Literal["put_view"]
    view: View

    def to_domain(self) -> domain_commands.PutView:
        return domain_commands.PutView(self.view)


class PutFolderCommand(ArchitectureDTO):
    kind: Literal["put_folder"]
    folder: ViewFolder

    def to_domain(self) -> domain_commands.PutFolder:
        return domain_commands.PutFolder(self.folder)


class RemoveObjectCommand(ArchitectureDTO):
    kind: Literal["remove_object"]
    object_id: UUID

    def to_domain(self) -> domain_commands.RemoveObject:
        return domain_commands.RemoveObject(self.object_id)


class RemoveViewCommand(ArchitectureDTO):
    kind: Literal["remove_view"]
    view_id: UUID

    def to_domain(self) -> domain_commands.RemoveView:
        return domain_commands.RemoveView(self.view_id)


type DraftCommand = Annotated[
    RenameObjectCommand
    | MoveNodeCommand
    | PutObjectCommand
    | PutRelationshipCommand
    | SetRelationshipTargetCommand
    | PutViewCommand
    | PutFolderCommand
    | RemoveObjectCommand
    | RemoveViewCommand,
    Field(discriminator="kind"),
]


class EditDraft(ArchitectureDTO):
    expected_version: Annotated[int, Field(ge=1)]
    commands: Annotated[list[DraftCommand], Field(min_length=1, max_length=100)]


class ViewProjection(ArchitectureDTO):
    version: int
    view: View
    nodes: tuple[ProjectedNode, ...]
