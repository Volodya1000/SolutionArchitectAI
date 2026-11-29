import json
from hashlib import sha256 as calculate_sha256
from typing import Final
from uuid import UUID, uuid5

from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import SourceLocator

SOURCE_PIN_VALIDATOR_ID: Final[str] = "immutable_source_pin"
SOURCE_PIN_VALIDATOR_VERSION: Final[str] = "2"


def evidence_identity(
    document_id: UUID,
    version_id: UUID,
    sha256: str,
    fragment_id: UUID | None,
    locator: SourceLocator | None,
    quote: str | None,
) -> UUID:
    """Bind an evidence ID to origin and exact evidence, excluding display/status labels."""
    return uuid5(
        version_id, evidence_payload(document_id, version_id, sha256, fragment_id, locator, quote)
    )


def evidence_payload(
    document_id: UUID,
    version_id: UUID,
    sha256: str,
    fragment_id: UUID | None,
    locator: SourceLocator | None,
    quote: str | None,
) -> str:
    locator_fields: tuple[str, int, int, str, str] | None = (
        (locator.kind.value, locator.start, locator.end, locator.section, locator.path)
        if locator is not None
        else None
    )
    return json.dumps(
        (
            "source-evidence-v1",
            str(document_id),
            str(version_id),
            sha256,
            str(fragment_id) if fragment_id else None,
            locator_fields,
            quote,
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )


def pin_has_evidence(pin: SourcePin) -> bool:
    return pin.fragment_id is not None and pin.locator is not None and pin.quote is not None


def source_pin_input_digest(pin: SourcePin) -> str:
    payload: str = json.dumps(
        (
            "source-pin-input-v2",
            str(pin.id),
            evidence_payload(
                pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
            ),
            pin.parser_version,
            pin.parse_digest,
            pin.media_type,
            pin.original_name,
            pin.size_bytes,
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return calculate_sha256(payload.encode()).hexdigest()
