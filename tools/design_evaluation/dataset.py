from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import Final
from uuid import UUID

from pydantic import JsonValue, TypeAdapter, ValidationError

from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
    canonical_payload,
)
from solution_architect_ai.application.internal.documents.document_identity import (
    parse_digest,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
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
    ManifestCase,
    ManifestFile,
    VerifiedFact,
)

DATASET_ROOT: Final[Path] = Path(__file__).parent / "fixtures/design-reporting-v1"
PARSED_DOCUMENT: Final[TypeAdapter[ParsedDocument]] = TypeAdapter(ParsedDocument)


class DatasetFailure(ValueError):
    pass


@dataclass(frozen=True)
class EvaluationInputs:
    question: str
    task_id: UUID
    chat_id: UUID
    selected_requirement: EntityRevision
    selected_view_id: UUID
    runtime: JsonValue
    documents: tuple[ParsedDocument, ...]
    facts: tuple[VerifiedFact, ...]


INPUTS_ADAPTER: Final[TypeAdapter[EvaluationInputs]] = TypeAdapter(EvaluationInputs)


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    input: CaseInput
    annotation: CaseAnnotation
    model: ArchitectureModel
    documents: tuple[ParsedDocument, ...]

    def model_payload(self) -> str:
        """Only independently supplied inputs cross the model boundary."""
        inputs: EvaluationInputs = EvaluationInputs(
            self.input.question,
            self.input.task_id,
            self.input.chat_id,
            self.input.selected_requirement,
            self.input.selected_view_id,
            JSON_ADAPTER.validate_json(JsonArchitectureCodec().encode(self.model)),
            self.documents,
            self.input.facts,
        )
        return canonical_payload(inputs, INPUTS_ADAPTER)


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
    ):
        raise DatasetFailure(f"{name}: expected a canonical relative fixture path")
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise DatasetFailure(f"{name}: expected a server-owned relative fixture path")
    return path


def checked_file(root: Path, entry: ManifestFile) -> bytes:
    path: Path = safe_path(root, entry.path)
    try:
        raw: bytes = path.read_bytes()
    except OSError as error:
        raise DatasetFailure(f"{entry.path}: source artifact unavailable") from error
    if (len(raw), sha256(raw).hexdigest()) != (entry.size_bytes, entry.sha256):
        raise DatasetFailure(f"{entry.path}: hash/size mismatch")
    return raw


def verify_files(root: Path, manifest: DatasetManifest) -> dict[str, bytes]:
    content: dict[str, bytes] = {}
    entry: ManifestFile
    for entry in manifest.files:
        if entry.path in content:
            raise DatasetFailure(f"{entry.path}: duplicate manifest path")
        content[entry.path] = checked_file(root, entry)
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
    if document is None or fragment is None:
        raise DatasetFailure(f"{pin.id}: source document fragment is unavailable")
    origin_matches: bool = (pin.sha256, pin.parser_version, pin.parse_digest) == (
        document.sha256,
        document.parser_version,
        parse_digest(document),
    )
    identity_matches: bool = pin.id == evidence_identity(
        pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
    )
    quote_matches: bool = bool(pin.quote) and (pin.quote or "") in fragment.text
    if not all((origin_matches, identity_matches, quote_matches, pin.locator == fragment.locator)):
        raise DatasetFailure(f"{pin.id}: source pin does not bind the exact document fragment")


def verify_selection(case: CaseInput, model: ArchitectureModel) -> None:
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


def verify_input(
    case: CaseInput, model: ArchitectureModel, documents: tuple[ParsedDocument, ...]
) -> None:
    verify_selection(case, model)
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


def load_case(entry: ManifestCase, content: dict[str, bytes]) -> EvaluationCase:
    case: CaseInput = CaseInput.model_validate_json(content[entry.input_path])
    annotation: CaseAnnotation = CaseAnnotation.model_validate_json(content[entry.annotation_path])
    if (case.case_id, annotation.case_id) != (entry.case_id, entry.case_id):
        raise DatasetFailure(f"{entry.case_id}: case and annotation identity differ")
    decoded: DecodedModel = JsonArchitectureCodec().decode(content[case.runtime_path].decode())
    if decoded.model is None or not decoded.validation.valid:
        raise DatasetFailure(f"{entry.case_id}: runtime model fails Domain validation")
    documents: tuple[ParsedDocument, ...] = tuple(
        checked_document(item, content) for item in case.documents
    )
    verify_input(case, decoded.model, documents)
    return EvaluationCase(case.case_id, case, annotation, decoded.model, documents)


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
        return EvaluationDataset(
            manifest.dataset_version,
            manifest.annotation_version,
            sha256(manifest_raw).hexdigest(),
            tuple(load_case(entry, content) for entry in manifest.cases),
        )
    except (OSError, KeyError, ValidationError) as error:
        raise DatasetFailure("Dataset artifact is missing or has an invalid schema") from error
