"""Only catalogue records present in the canonical server delta appear in the review."""

from typing import Literal
from uuid import UUID

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalDelta,
    SubjectChange,
)
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)


def link_description(item: Relationship, names: dict[UUID, str]) -> list[str]:
    lines: list[str] = []
    lines.append(f"{names[item.source_id]} → {names[item.target_id]}")
    if item.kind == RelationshipKind.DATA_FLOW:
        mode: str = {
            AccessMode.READ: "Чтение",
            AccessMode.WRITE: "Запись",
            AccessMode.READ_WRITE: "Чтение и запись",
            AccessMode.NOT_APPLICABLE: "Передача",
        }[item.semantics.access_mode]
        lines.append(mode + " · " + ", ".join(names[k] for k in item.semantics.data_ids))
        if item.semantics.interaction_id:
            lines.append("Вызов · " + names[item.semantics.interaction_id])
    return lines


def transport_description(
    item: ArchitectureObject | Relationship, names: dict[UUID, str]
) -> list[str]:
    lines: list[str] = []
    if isinstance(item, Relationship) and item.semantics.interface_id:
        lines.append("Интерфейс · " + names[item.semantics.interface_id])
    for field, label in (
        ("protocol", "Протокол"),
        ("port", "Порт"),
        ("security", "Защита и доступ"),
        ("mode", "Режим вызова"),
    ):
        setting: str | None = attribute_text(item.attributes, field)
        if setting:
            lines.append(f"{label} · {setting}")
    return lines


def data_description(item: ArchitectureObject, names: dict[UUID, str]) -> list[str]:
    lines: list[str] = []
    if item.owner_id:
        lines.append("Владелец · " + names[item.owner_id])
    lines.append("Хранение · " + (names[item.storage_id] if item.storage_id else "без сохранения"))
    return lines


def description(
    item: ArchitectureObject | Relationship, names: dict[UUID, str], *, transport: bool = False
) -> str:
    lines: list[str] = [f"{item.name} · ред. {item.revision}"]
    if isinstance(item, Relationship):
        lines.extend(link_description(item, names))
    elif item.kind == ObjectKind.DATA:
        lines.extend(data_description(item, names))
    if transport:
        lines.extend(transport_description(item, names))
    for key in ("responsibility", "description", "purpose", "readiness"):
        value: str | None = attribute_text(item.attributes, key)
        if value:
            lines.append(value)
    return "\n".join(lines)


def projection(item: ArchitectureObject | Relationship) -> Literal["data", "interactions", "both"]:
    if isinstance(item, Relationship):
        return "interactions" if item.kind == RelationshipKind.INTERACTION else "data"
    return "data" if item.kind == ObjectKind.DATA else "both"


def reviewed_deltas(
    base: ArchitectureModel, preview: DesignPreview, *, transport: bool = False
) -> tuple[ProposalDelta, ...]:
    if not preview.candidate:
        return ()
    previous: dict[UUID, ArchitectureObject | Relationship] = {
        **{i.id: i for i in base.objects},
        **{r.id: r for r in base.relationships},
    }
    current: dict[UUID, ArchitectureObject | Relationship] = {
        **{i.id: i for i in preview.candidate.objects},
        **{r.id: r for r in preview.candidate.relationships},
    }
    old_names: dict[UUID, str] = {i.id: i.name for i in previous.values()}
    new_names: dict[UUID, str] = {i.id: i.name for i in current.values()}
    changes: list[ProposalDelta] = []
    for delta in preview.diff:
        subject: SubjectChange | None = None
        if delta.path.startswith(("objects/", "relationships/")):
            key: UUID = UUID(delta.path.split("/")[1].removesuffix(".json"))
            subject = SubjectChange(
                projection="interactions" if transport else projection(current[key]),
                before=description(previous[key], old_names, transport=transport)
                if key in previous
                else None,
                after=description(current[key], new_names, transport=transport),
            )
        changes.append(
            ProposalDelta(path=delta.path, before=delta.before, after=delta.after, subject=subject)
        )
    return tuple(changes)
