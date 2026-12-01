"""Small runtime model for the explicit stage 5 demo; no documentary BRD conversion."""

from uuid import UUID

from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
    TaskArchitectureScope,
    View,
    ViewEdge,
    ViewFolder,
    ViewNode,
)


def demo_id(number: int) -> UUID:
    return UUID(f"50000000-0000-4000-8000-{number:012d}")


def demo_model(workspace_id: UUID, task_id: UUID) -> ArchitectureModel:
    provenance: Provenance = Provenance(
        "manual",
        "Демонстрация этапа 5",
        basis=("Синтетический runtime пример без BRD",),
    )
    return ArchitectureModel(
        workspace_id,
        "Демонстрация отчётности",
        objects=(
            ArchitectureObject(demo_id(1), "Сервис отчётности", ObjectKind.COMPONENT, provenance),
            ArchitectureObject(demo_id(2), "Хранилище отчётов", ObjectKind.DATA, provenance),
        ),
        relationships=(
            Relationship(
                demo_id(3),
                "Данные отчёта",
                RelationshipKind.DATA_FLOW,
                demo_id(2),
                demo_id(1),
                provenance,
            ),
            Relationship(
                demo_id(4),
                "Запрос данных",
                RelationshipKind.INTERACTION,
                demo_id(1),
                demo_id(2),
                provenance,
            ),
        ),
        folders=(ViewFolder(demo_id(5), "Отчётность"),),
        views=(
            View(
                demo_id(6),
                "Потоки данных отчётности",
                demo_id(5),
                "data_flow",
                nodes=(
                    ViewNode(demo_id(7), demo_id(1)),
                    ViewNode(demo_id(8), demo_id(2)),
                ),
                edges=(ViewEdge(demo_id(9), demo_id(3), demo_id(8), demo_id(7)),),
            ),
            View(
                demo_id(10),
                "Взаимодействия отчётности",
                demo_id(5),
                "interaction",
                nodes=(
                    ViewNode(demo_id(11), demo_id(1)),
                    ViewNode(demo_id(12), demo_id(2)),
                ),
                edges=(ViewEdge(demo_id(13), demo_id(4), demo_id(11), demo_id(12)),),
            ),
        ),
        tree_order=(demo_id(5), demo_id(6), demo_id(10)),
        scope=TaskArchitectureScope(task_id, "Просмотр модели"),
    )
