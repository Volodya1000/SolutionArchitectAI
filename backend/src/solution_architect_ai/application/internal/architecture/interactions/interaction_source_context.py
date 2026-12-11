"""Ordered source references local to one prompt; input records are never mutated."""

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    canonical_json,
)


class SourceReferenceRegistry:
    """Assign stable first-seen references to canonical source identities."""

    def __init__(self, prefix: str) -> None:
        self._prefix: str = prefix
        self._identities: dict[str, str] = {}
        self._records: list[JsonValue] = []

    @property
    def records(self) -> list[JsonValue]:
        return list(self._records)

    def reference(self, value: dict[str, JsonValue]) -> str:
        identity: str = canonical_json(value)
        if identity not in self._identities:
            reference: str = f"{self._prefix}{len(self._identities) + 1}"
            self._identities[identity] = reference
            self._records.append({"ref": reference, **value})
        return self._identities[identity]


def prompt_sources(payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
    model: JsonValue = payload.get("model")
    if not isinstance(model, dict):
        return payload
    sources: JsonValue = model.get("sources")
    if not isinstance(sources, list):
        return payload
    documents: SourceReferenceRegistry = SourceReferenceRegistry("P")
    locations: SourceReferenceRegistry = SourceReferenceRegistry("LOC")
    compacted: list[JsonValue] = [
        _compact_source_identity(source, documents, locations)
        if isinstance(source, dict)
        else source
        for source in sources
    ]
    return {
        **payload,
        "model": {
            **model,
            "sources": compacted,
            "documents": documents.records,
            "locations": locations.records,
        },
    }


def _compact_source_identity(
    source: dict[str, JsonValue],
    documents: SourceReferenceRegistry,
    locations: SourceReferenceRegistry,
) -> dict[str, JsonValue]:
    document: dict[str, JsonValue] = {
        key: source[key] for key in ("document_id", "version_id", "sha256") if key in source
    }
    document_ref: str = documents.reference(document)
    location: dict[str, JsonValue] = {
        "document_ref": document_ref,
        "locator": source.get("locator"),
    }
    return {
        **{
            key: value
            for key, value in source.items()
            if key not in {*document, "fragment_id", "locator"}
        },
        "location_ref": locations.reference(location),
    }
