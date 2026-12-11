"""User supplied catalogue and exact accepted-analysis basis for the first view."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from solution_architect_ai.application.models.inbound.architecture_dto import ArchitectureDTO
from solution_architect_ai.domain.architecture.model import Attribute, ObjectKind

type CatalogName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)
]
type CatalogDigest = Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]


class CatalogObject(ArchitectureDTO):
    id: UUID
    name: CatalogName
    kind: ObjectKind
    owner_id: UUID | None = None
    storage_id: UUID | None = None
    platform_id: UUID | None = None
    attributes: Annotated[tuple[Attribute, ...], Field(max_length=50)] = ()


class ArchitectureCatalog(ArchitectureDTO):
    objects: Annotated[tuple[CatalogObject, ...], Field(min_length=1, max_length=200)]


class ImportCatalog(ArchitectureDTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    expected_digest: CatalogDigest
    expected_analysis_id: UUID
    expected_cycle: Annotated[int, Field(ge=0)]
    catalog: ArchitectureCatalog
    view_name: CatalogName
    object_ids: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=200)]
