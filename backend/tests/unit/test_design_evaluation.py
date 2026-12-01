import shutil
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from tools.design_evaluation.dataset import (
    DATASET_ROOT,
    DatasetFailure,
    EvaluationCase,
    EvaluationDataset,
    load_dataset,
)
from tools.design_evaluation.models import CaseAnnotation, DatasetManifest, ManifestFile


def copy_dataset(tmp_path: Path) -> Path:
    return Path(shutil.copytree(DATASET_ROOT, tmp_path / "dataset"))


def test_frozen_dataset_contains_nine_valid_runtime_slices_and_real_source_pins() -> None:
    dataset: EvaluationDataset = load_dataset()
    assert dataset.version == "design-reporting-v1"
    assert dataset.annotation_version == "design-reporting-annotation-v1"
    assert tuple(case.case_id for case in dataset.cases) == tuple(
        f"DR-{number:02}" for number in range(1, 10)
    )
    case: EvaluationCase
    for case in dataset.cases:
        assert validate_model(case.model).valid
        assert case.model.scope is not None
        assert case.model.scope.task_id == case.input.task_id
        assert case.model.analysis is not None
        assert case.model.analysis.completed_at is not None
        assert case.model.sources
        assert case.annotation.required_reactions
        assert case.annotation.allowed
        assert case.annotation.forbidden


def test_dataset_rejects_changed_source_bytes_before_model_input_is_available(
    tmp_path: Path,
) -> None:
    root: Path = copy_dataset(tmp_path)
    source: Path = root / "sources/01.md.source"
    source.write_bytes(source.read_bytes() + b"Changed responsibility.\n")
    with pytest.raises(DatasetFailure, match=r"sources/01.md.source.*hash"):
        load_dataset(root)


def test_dataset_rejects_manifest_path_escape(tmp_path: Path) -> None:
    root: Path = copy_dataset(tmp_path)
    manifest_path: Path = root / "manifest.json"
    manifest: DatasetManifest = DatasetManifest.model_validate_json(manifest_path.read_bytes())
    manifest = manifest.model_copy(
        update={
            "files": (
                manifest.files[0].model_copy(update={"path": "../outside.md"}),
                *manifest.files[1:],
            )
        }
    )
    manifest_path.write_text(manifest.model_dump_json(), encoding="utf-8")
    with pytest.raises(DatasetFailure, match="relative"):
        load_dataset(root)


def test_independent_annotation_changes_never_enter_model_input(tmp_path: Path) -> None:
    before: EvaluationDataset = load_dataset()
    root: Path = copy_dataset(tmp_path)
    labels_path: Path = root / "annotations/01.json"
    labels: CaseAnnotation = CaseAnnotation.model_validate_json(labels_path.read_bytes())
    marker: Final[str] = "SECRET_EXPECTED_VERDICT_MUST_NOT_REACH_MODEL"
    labels = labels.model_copy(update={"required_reactions": (marker,)})
    labels_path.write_text(labels.model_dump_json(), encoding="utf-8")
    manifest_path: Path = root / "manifest.json"
    manifest: DatasetManifest = DatasetManifest.model_validate_json(manifest_path.read_bytes())
    files: tuple[ManifestFile, ...] = tuple(
        item.model_copy(
            update={
                "sha256": sha256(labels_path.read_bytes()).hexdigest(),
                "size_bytes": labels_path.stat().st_size,
            }
        )
        if item.path == "annotations/01.json"
        else item
        for item in manifest.files
    )
    manifest = manifest.model_copy(update={"files": files})
    manifest_path.write_text(manifest.model_dump_json(), encoding="utf-8")

    after: EvaluationDataset = load_dataset(root)
    assert after.cases[0].annotation.required_reactions == (marker,)
    assert after.cases[0].model_payload() == before.cases[0].model_payload()
    assert marker not in after.cases[0].model_payload()


def test_data_owner_case_is_schema_valid_but_domain_rejects_component_owner() -> None:
    case: EvaluationCase = load_dataset().cases[7]
    owner: ArchitectureObject = next(
        item for item in case.model.objects if item.kind == ObjectKind.DATA
    )
    candidate: ArchitectureModel = replace(
        case.model,
        objects=(
            *case.model.objects,
            ArchitectureObject(
                UUID("99999999-9999-4999-8999-999999999999"),
                "Внутренний обработчик",
                ObjectKind.COMPONENT,
                Provenance("evaluation", "Synthetic fixture"),
                owner_id=owner.id,
            ),
        ),
    )
    assert any(issue.field == "owner_id" for issue in validate_model(candidate).issues)
