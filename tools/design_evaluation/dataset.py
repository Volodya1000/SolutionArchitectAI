import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Final

from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.models import (
    CaseAnnotation,
    CaseInput,
    DatasetManifest,
    InputDocument,
    ManifestFile,
    VerifiedFact,
)

DATASET_ROOT: Final[Path] = Path(__file__).parent / "fixtures/design-reporting-v1"
PARSED_DOCUMENT: Final[TypeAdapter[ParsedDocument]] = TypeAdapter(ParsedDocument)


class DatasetFailure(ValueError):
    pass


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    input: CaseInput
    annotation: CaseAnnotation
    model: ArchitectureModel
    documents: tuple[ParsedDocument, ...]

    def model_payload(self) -> str:
        """Only independently supplied inputs cross the model boundary."""
        return json.dumps(
            {
                "question": self.input.question,
                "task_id": str(self.input.task_id),
                "chat_id": str(self.input.chat_id),
                "selected_requirement": self.input.model_dump(mode="json")["selected_requirement"],
                "selected_view_id": str(self.input.selected_view_id),
                "runtime": json.loads(JsonArchitectureCodec().encode(self.model)),
                "documents": [
                    PARSED_DOCUMENT.dump_python(item, mode="json") for item in self.documents
                ],
                "facts": [item.model_dump(mode="json") for item in self.input.facts],
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )


@dataclass(frozen=True)
class EvaluationDataset:
    version: str
    annotation_version: str
    manifest_sha256: str
    cases: tuple[EvaluationCase, ...]


def safe_path(root: Path, name: str) -> Path:
    relative: PurePosixPath = PurePosixPath(name)
    path: Path = root / name
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or relative.as_posix() != name
        or "\\" in name
        or not path.resolve().is_relative_to(root.resolve())
        or path.is_symlink()
    ):
        raise DatasetFailure(f"{name}: expected a canonical relative fixture path")
    return path


def verify_files(root: Path, manifest: DatasetManifest) -> dict[str, bytes]:
    content: dict[str, bytes] = {}
    entry: ManifestFile
    for entry in manifest.files:
        path: Path = safe_path(root, entry.path)
        if entry.path in content:
            raise DatasetFailure(f"{entry.path}: duplicate manifest path")
        try:
            raw: bytes = path.read_bytes()
        except OSError as error:
            raise DatasetFailure(f"{entry.path}: source artifact unavailable") from error
        if len(raw) != entry.size_bytes or sha256(raw).hexdigest() != entry.sha256:
            raise DatasetFailure(f"{entry.path}: hash/size mismatch")
        content[entry.path] = raw
    actual: set[str] = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path != root / "manifest.json"
    }
    if actual != set(content):
        raise DatasetFailure("Fixture files and manifest entries differ")
    return content


def checked_document(entry: InputDocument, content: dict[str, bytes]) -> ParsedDocument:
    parsed: ParsedDocument = PARSED_DOCUMENT.validate_json(content[entry.parsed_path])
    actual: ParsedDocument = DocumentParser().parse(
        parsed.file_id,
        parsed.version_id,
        content[entry.source_path],
        entry.original_name,
        entry.mime_type,
    )
    if actual != parsed:
        raise DatasetFailure(f"{entry.parsed_path}: saved parse differs from source bytes")
    return parsed


def verify_pin(pin: SourcePin, documents: tuple[ParsedDocument, ...]) -> None:
    document: ParsedDocument | None = next(
        (
            item
            for item in documents
            if (item.file_id, item.version_id) == (pin.document_id, pin.version_id)
        ),
        None,
    )
    fragment: DocumentFragment | None = (
        next((item for item in document.fragments if item.fragment_id == pin.fragment_id), None)
        if document is not None
        else None
    )
    if (
        document is None
        or fragment is None
        or pin.sha256 != document.sha256
        or pin.parser_version != document.parser_version
        or pin.parse_digest != parse_digest(document)
        or pin.locator != fragment.locator
        or not pin.quote
        or pin.quote not in fragment.text
        or pin.id
        != evidence_identity(
            pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
        )
    ):
        raise DatasetFailure(f"{pin.id}: source pin does not bind the exact document fragment")


def verify_input(
    case: CaseInput, model: ArchitectureModel, documents: tuple[ParsedDocument, ...]
) -> None:
    if model.scope is None or model.scope.task_id != case.task_id:
        raise DatasetFailure(f"{case.case_id}: runtime task scope differs")
    if not any(item.id == case.selected_view_id for item in model.views):
        raise DatasetFailure(f"{case.case_id}: selected view is unavailable")
    if not any(
        (item.id, item.revision)
        == (case.selected_requirement.id, case.selected_requirement.revision)
        for item in model.requirements
    ):
        raise DatasetFailure(f"{case.case_id}: selected requirement revision is unavailable")
    pin: SourcePin
    pins: tuple[SourcePin, ...] = tuple(
        item for item in model.sources if isinstance(item, SourcePin)
    )
    if len(pins) != len(model.sources):
        raise DatasetFailure(f"{case.case_id}: legacy evidence is not an evaluation source pin")
    for pin in pins:
        verify_pin(pin, documents)
    fact: VerifiedFact
    for fact in case.facts:
        if not any(pin.id == fact.source_id and pin.quote == fact.statement for pin in pins):
            raise DatasetFailure(
                f"{case.case_id}/{fact.fact_id}: fact lacks its exact pinned quote"
            )


def load_dataset(root: Path = DATASET_ROOT) -> EvaluationDataset:
    try:
        manifest_raw: bytes = (root / "manifest.json").read_bytes()
        manifest: DatasetManifest = DatasetManifest.model_validate_json(manifest_raw)
        content: dict[str, bytes] = verify_files(root, manifest)
        expected: tuple[str, ...] = tuple(f"DR-{number:02}" for number in range(1, 10))
        if tuple(item.case_id for item in manifest.cases) != expected:
            raise DatasetFailure(
                "design-reporting-v1 requires exactly the fixed nine ordered cases"
            )
        cases: list[EvaluationCase] = []
        for entry in manifest.cases:
            case: CaseInput = CaseInput.model_validate_json(content[entry.input_path])
            annotation: CaseAnnotation = CaseAnnotation.model_validate_json(
                content[entry.annotation_path]
            )
            if (case.case_id, annotation.case_id) != (entry.case_id, entry.case_id):
                raise DatasetFailure(f"{entry.case_id}: case and annotation identity differ")
            decoded: DecodedModel = JsonArchitectureCodec().decode(
                content[case.runtime_path].decode()
            )
            if decoded.model is None or not decoded.validation.valid:
                raise DatasetFailure(f"{entry.case_id}: runtime model fails Domain validation")
            documents: tuple[ParsedDocument, ...] = tuple(
                checked_document(item, content) for item in case.documents
            )
            verify_input(case, decoded.model, documents)
            cases.append(EvaluationCase(case.case_id, case, annotation, decoded.model, documents))
        return EvaluationDataset(
            manifest.dataset_version,
            manifest.annotation_version,
            sha256(manifest_raw).hexdigest(),
            tuple(cases),
        )
    except (OSError, KeyError, ValidationError) as error:
        raise DatasetFailure("Dataset artifact is missing or has an invalid schema") from error
