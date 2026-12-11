from dataclasses import replace
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.workspace.catalog_import import (
    catalog_candidate,
    catalog_payload_digest,
)
from solution_architect_ai.application.models.inbound.catalog_models import (
    ArchitectureCatalog,
    CatalogObject,
    ImportCatalog,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.model import ArchitectureModel, ObjectKind
from solution_architect_ai.domain.architecture.validation import validate_model

WORKSPACE: Final[UUID] = UUID(int=1)
RUN: Final[UUID] = UUID(int=2)
TASK: Final[UUID] = UUID(int=3)
SYSTEM: Final[UUID] = UUID(int=4)
COMPONENT: Final[UUID] = UUID(int=5)


def catalog_command() -> ImportCatalog:
    return ImportCatalog(
        operation_id=UUID(int=6),
        expected_version=8,
        expected_digest="a" * 64,
        expected_analysis_id=RUN,
        expected_cycle=2,
        catalog=ArchitectureCatalog(
            objects=(
                CatalogObject(id=SYSTEM, name="Платежи", kind=ObjectKind.SYSTEM),
                CatalogObject(
                    id=COMPONENT, name="Сверка", kind=ObjectKind.COMPONENT, owner_id=SYSTEM
                ),
            )
        ),
        view_name="Сверка платежей",
        object_ids=(COMPONENT,),
    )


def accepted_model() -> ArchitectureModel:
    return ArchitectureModel(
        WORKSPACE,
        "Проект платежей",
        analysis=AnalysisSnapshot(
            RUN, 2, 3, "b" * 64, (), completed_at=datetime(2026, 12, 9, tzinfo=UTC)
        ),
    )


def test_catalog_preserves_accepted_basis_and_selects_first_view_by_object_id() -> None:
    model: ArchitectureModel = accepted_model()
    candidate: ArchitectureModel = catalog_candidate(
        model, catalog_command(), author="Архитектор", task_id=TASK
    )
    assert candidate.analysis == model.analysis
    assert candidate.requirements == model.requirements
    assert candidate.sources == model.sources
    assert tuple(item.name for item in candidate.objects) == ("Платежи", "Сверка")
    assert candidate.objects[1].owner_id == SYSTEM
    assert candidate.objects[0].provenance.author == "Архитектор"
    assert candidate.objects[0].quality.status == "needs_review"
    assert candidate.objects[0].approval.status == "not_requested"
    assert len(candidate.views) == 1
    assert candidate.views[0].name == "Сверка платежей"
    assert tuple(node.object_id for node in candidate.views[0].nodes) == (COMPONENT,)
    assert candidate.scope is not None
    assert candidate.scope.task_id == TASK
    assert validate_model(candidate).valid
    assert candidate == catalog_candidate(
        model, catalog_command(), author="Архитектор", task_id=TASK
    )


@pytest.mark.parametrize(
    "defect", ["run", "cycle", "duplicate_catalog", "duplicate_view", "unknown_view", "nonempty"]
)
def test_catalog_rejects_wrong_basis_or_invalid_membership(defect: str) -> None:
    command: ImportCatalog = catalog_command()
    model: ArchitectureModel = accepted_model()
    defects: dict[str, dict[str, object]] = {
        "run": {"expected_analysis_id": UUID(int=99)},
        "cycle": {"expected_cycle": 1},
        "duplicate_catalog": {
            "catalog": ArchitectureCatalog(
                objects=(command.catalog.objects[0], command.catalog.objects[0])
            )
        },
        "duplicate_view": {"object_ids": (SYSTEM, SYSTEM)},
        "unknown_view": {"object_ids": (UUID(int=99),)},
    }
    payload: dict[str, object] = command.model_dump() | defects.get(defect, {})
    if defect == "nonempty":
        model = replace(
            model, objects=catalog_candidate(model, command, author="A", task_id=TASK).objects
        )
    with pytest.raises(ArchitectureFailure):
        catalog_candidate(model, ImportCatalog.model_validate(payload), author="A", task_id=TASK)


@pytest.mark.parametrize(
    "field", ["expected_cycle", "object_ids", "catalog", "view_name", "expected_version"]
)
def test_receipt_digest_binds_full_catalog_and_basis(field: str) -> None:
    command: ImportCatalog = catalog_command()
    payload: dict[str, object] = command.model_dump()
    changes: dict[str, object] = {
        "expected_cycle": 3,
        "object_ids": (SYSTEM,),
        "catalog": ArchitectureCatalog(
            objects=(CatalogObject(id=SYSTEM, name="Иное имя", kind=ObjectKind.SYSTEM),)
        ),
        "view_name": "Другой вид",
        "expected_version": 9,
    }
    payload[field] = changes[field]
    assert catalog_payload_digest(UUID(int=7), command) != catalog_payload_digest(
        UUID(int=7), ImportCatalog.model_validate(payload)
    )
    assert catalog_payload_digest(UUID(int=7), command) != catalog_payload_digest(
        UUID(int=8), command
    )
