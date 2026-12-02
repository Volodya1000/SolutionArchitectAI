"""Held-out synthetic perturbations; regenerate and verify every affected source pin."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import uuid5

from pydantic import JsonValue, TypeAdapter

from solution_architect_ai.application.internal.documents.document_identity import parse_digest
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import DATASET_ROOT, EvaluationCase, verify_input
from tools.design_evaluation.models import CaseInput, InputDocument

JSON: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)
PIN: Final[TypeAdapter[SourcePin]] = TypeAdapter(SourcePin)


def renamed(text: str, names: dict[str, str]) -> str:
    old: str
    new: str
    for old, new in sorted(names.items(), key=lambda item: len(item[0]), reverse=True):
        text = text.replace(old, new)
    return text


def remap_json(value: JsonValue, names: dict[str, str], pins: dict[str, SourcePin]) -> JsonValue:
    if isinstance(value, dict):
        pin_value: JsonValue = remapped_pin(value, pins)
        if pin_value is not None:
            return pin_value
        return {key: remap_json(item, names, pins) for key, item in value.items()}
    if isinstance(value, list):
        return [remap_json(item, names, pins) for item in value]
    if isinstance(value, str):
        return str(pins[value].id) if value in pins else renamed(value, names)
    return value


def control_documents(case: EvaluationCase, names: dict[str, str]) -> tuple[ParsedDocument, ...]:
    documents: list[ParsedDocument] = []
    entry: InputDocument
    original: ParsedDocument
    for entry, original in zip(case.input.documents, case.documents, strict=True):
        raw: bytes = renamed((DATASET_ROOT / entry.source_path).read_text(), names).encode()
        documents.append(
            DocumentParser().parse(
                original.file_id,
                uuid5(original.version_id, "held-out-name-order-wording-v2"),
                raw,
                entry.original_name,
                entry.mime_type,
            )
        )
    return tuple(documents)


def control_pins(
    case: EvaluationCase, documents: tuple[ParsedDocument, ...], names: dict[str, str]
) -> dict[str, SourcePin]:
    pins: dict[str, SourcePin] = {}
    for source in case.model.sources:
        if not isinstance(source, SourcePin):
            raise ValueError("Control requires verified SourcePins")
        pin: SourcePin = source
        document: ParsedDocument = next(
            item for item in documents if item.file_id == pin.document_id
        )
        quote: str = renamed(pin.quote or "", names)
        fragment: DocumentFragment = next(
            item
            for item in document.fragments
            if item.locator == pin.locator and quote in item.text
        )
        pins[str(pin.id)] = replace(
            pin,
            id=evidence_identity(
                document.file_id,
                document.version_id,
                document.sha256,
                fragment.fragment_id,
                fragment.locator,
                quote,
            ),
            version_id=document.version_id,
            sha256=document.sha256,
            size_bytes=len(
                renamed(
                    (
                        DATASET_ROOT
                        / case.input.documents[
                            next(
                                index
                                for index, item in enumerate(case.documents)
                                if item.file_id == document.file_id
                            )
                        ].source_path
                    ).read_text(),
                    names,
                ).encode()
            ),
            fragment_id=fragment.fragment_id,
            locator=fragment.locator,
            quote=quote,
            parser_version=document.parser_version,
            parse_digest=parse_digest(document),
        )
    return pins


def control_case(case: EvaluationCase, output: Path) -> EvaluationCase:
    names: dict[str, str] = {
        item.name: "Neutral-" + sha256(str(item.id).encode()).hexdigest()[:8]
        for item in case.model.objects
    }
    documents: tuple[ParsedDocument, ...] = control_documents(case, names)
    pins: dict[str, SourcePin] = control_pins(case, documents, names)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    model_value: JsonValue = remap_json(JSON.validate_json(codec.encode(case.model)), names, pins)
    decoded: DecodedModel = codec.decode(JSON.dump_json(model_value).decode())
    if decoded.model is None or not decoded.validation.valid:
        raise ValueError("Perturbed model fails Domain validation")
    input_value: JsonValue = remap_json(
        JSON.validate_json(case.input.model_dump_json()), names, pins
    )
    assert isinstance(input_value, dict)
    input_value["question"] = (
        str(input_value["question"])
        + " Проверь основания выбора и объясни ограничения перед предложением изменения."
    )
    inputs: CaseInput = CaseInput.model_validate_json(JSON.dump_json(input_value))
    result: EvaluationCase = EvaluationCase(
        case.case_id, inputs, case.annotation, decoded.model, documents
    )
    verify_input(inputs, decoded.model, documents)
    output.write_text(
        JSON.dump_json(
            {
                "control_version": "held-out-name-order-wording-v2",
                "model": model_value,
                "input": input_value,
                "model_payload": JSON.validate_json(result.model_payload()),
                "source_id_mapping": {key: str(pin.id) for key, pin in pins.items()},
                "name_mapping": JSON.validate_python(names),
            },
            indent=2,
        ).decode()
        + "\n"
    )
    return result


def remapped_pin(value: dict[str, JsonValue], pins: dict[str, SourcePin]) -> JsonValue:
    identity: JsonValue = value.get("id")
    if (
        {"document_id", "fragment_id", "parse_digest"} <= value.keys()
        and isinstance(identity, str)
        and identity in pins
    ):
        return JSON.validate_json(PIN.dump_json(pins[identity]))
    return None
