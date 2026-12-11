from copy import deepcopy

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.interactions.interaction_history_context import (
    prompt_change,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_source_context import (
    SourceReferenceRegistry,
    prompt_sources,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_table_context import (
    prompt_tables,
)


def test_registry_deduplicates_canonical_identity_in_first_seen_order() -> None:
    registry: SourceReferenceRegistry = SourceReferenceRegistry("LOC")
    first: dict[str, JsonValue] = {"document_ref": "P1", "locator": {"line": 7}}
    same: dict[str, JsonValue] = {"locator": {"line": 7}, "document_ref": "P1"}
    second: dict[str, JsonValue] = {"document_ref": "P1", "locator": None}

    assert registry.reference(first) == "LOC1"
    assert registry.reference(second) == "LOC2"
    assert registry.reference(same) == "LOC1"
    snapshot: list[JsonValue] = registry.records
    snapshot.clear()
    assert registry.records == [{"ref": "LOC1", **first}, {"ref": "LOC2", **second}]


def test_source_and_table_projections_preserve_input_and_order() -> None:
    payload: dict[str, JsonValue] = {
        "model": {
            "sources": [
                {
                    "id": "S2",
                    "document_id": "doc",
                    "version_id": "v1",
                    "sha256": "abc",
                    "locator": {"line": 4},
                },
                {
                    "id": "S1",
                    "document_id": "doc",
                    "version_id": "v1",
                    "sha256": "abc",
                    "locator": {"line": 4},
                },
            ]
        }
    }
    original: dict[str, JsonValue] = deepcopy(payload)
    projected: dict[str, JsonValue] = prompt_sources(payload)
    before_tables: dict[str, JsonValue] = deepcopy(projected)
    tabular: dict[str, JsonValue] = prompt_tables(projected)

    assert payload == original
    assert projected == before_tables
    assert tabular == {
        "model": {
            "sources": {
                "columns": ["id", "location_ref"],
                "rows": [["S2", "LOC1"], ["S1", "LOC1"]],
            },
            "documents": [{"ref": "P1", "document_id": "doc", "version_id": "v1", "sha256": "abc"}],
            "locations": [{"ref": "LOC1", "document_ref": "P1", "locator": {"line": 4}}],
        }
    }


def test_history_decoding_does_not_mutate_saved_change() -> None:
    change: dict[str, JsonValue] = {
        "path": "objects/id.json",
        "before": '{"id":"id","name":"old"}',
        "after": '{"id":"id","name":"new"}',
    }
    original: dict[str, JsonValue] = deepcopy(change)

    result: dict[str, JsonValue] | None = prompt_change(change, {"id": "O1"}, {})

    assert change == original
    assert result == {
        "path": "objects/O1.json",
        "before": {"name": "old"},
        "after": {"name": "new"},
    }
