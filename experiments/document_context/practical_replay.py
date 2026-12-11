"""Recheck the bounded project-document recording without a model call."""

import gzip
from hashlib import sha256
from pathlib import Path
from typing import Final

from pydantic import BaseModel

from experiments.document_context.practical import RecordedAttempt
from solution_architect_ai.application.internal.agents.extraction_result_mapper import verify_result
from solution_architect_ai.application.internal.context.context_models import ContextPack
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.application.models.outbound.structured_models import StructuredResponse
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder

ROOT: Final[Path] = Path(__file__).parent / "practical"


class Manifest(BaseModel):
    recordings_sha256: str
    implementation_sha: str
    sources: dict[str, str]


class DocumentRecord(BaseModel):
    source: str
    sha256: str
    parsed: ParsedDocument
    context: ContextPack
    status: str
    extraction: RequirementsExtraction
    mapped: PartResult
    attempts: list[RecordedAttempt]


class PracticalRecord(BaseModel):
    implementation_sha: str
    documents: list[DocumentRecord]


def verify_practical_recording() -> None:
    manifest: Manifest = Manifest.model_validate_json((ROOT / "manifest.json").read_bytes())
    archive: bytes = (ROOT / "recordings.json.gz").read_bytes()
    if sha256(archive).hexdigest() != manifest.recordings_sha256:
        raise ValueError("Practical recording changed")
    for name, expected in manifest.sources.items():
        if (
            Path(name).name != name
            or sha256((ROOT / "sources" / name).read_bytes()).hexdigest() != expected
        ):
            raise ValueError("Practical source changed")
    with gzip.open(ROOT / "recordings.json.gz", "rb") as stream:
        payload: bytes = stream.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("Practical recording exceeds its replay limit")
    record: PracticalRecord = PracticalRecord.model_validate_json(payload)
    assert record.implementation_sha == manifest.implementation_sha
    assert len(record.documents) == 2
    for document in record.documents:
        assert document.status == "validated_candidate"
        assert document.sha256 == document.parsed.sha256
        assert document.sha256 in manifest.sources.values()
        assert len(document.context.parts) == len(document.attempts) == 1
        attempt: RecordedAttempt = document.attempts[0]
        decoded: RequirementsExtraction = PydanticResponseDecoder().decode(
            StructuredResponse[RequirementsExtraction](
                text=attempt.text or "", finish_reason=attempt.finish_reason
            ),
            RequirementsExtraction,
        )
        assert decoded == document.extraction
        actual: PartResult = verify_result(decoded, document.context.parts[0])
        assert actual.model_dump(
            exclude={"requirements": {"__all__": {"id"}}}
        ) == document.mapped.model_dump(exclude={"requirements": {"__all__": {"id"}}})
        for requirement in actual.requirements:
            for source in requirement.sources:
                assert source.status == "verified"
                raw: str = next(
                    fragment.text
                    for fragment in document.parsed.fragments
                    if str(fragment.fragment_id) == source.fragment_id
                )
                assert source.quote in raw


if __name__ == "__main__":
    verify_practical_recording()
