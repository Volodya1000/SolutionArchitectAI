from dataclasses import replace
from typing import Final
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    canonical_fragments,
    neighboring_fragments,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus

PROFILE: Final[ModelProfile] = ModelProfile("test", StructuredMode.JSON_TEXT, 12288, 6912, 256)


def fragment() -> ContextFragment:
    return (
        ClarificationContextBuilder()
        .build((document(uuid4(), "abcdefghi"),), [], [], [], PROFILE)
        .part.fragments[0]
    )


@pytest.mark.parametrize(
    "chunks",
    [
        ((0, "abc"), (3, "defghi")),
        ((0, "abcdef"), (3, "defghi")),
        ((0, "abcdefghi"), (3, "def"), (0, "abcdefghi")),
    ],
)
def test_canonical_source_preserves_contiguous_overlapping_and_duplicate_spans(
    chunks: tuple[tuple[int, str], ...],
) -> None:
    original: ContextFragment = fragment()
    assert canonical_fragments(
        tuple(replace(original, offset=offset, text=text) for offset, text in chunks)
    ) == (original,)


@pytest.mark.parametrize(
    "kind", ["version", "locator", "sha", "file", "header", "length", "overlap", "gap"]
)
def test_canonical_source_rejects_conflicting_identity_or_missing_spans(kind: str) -> None:
    original: ContextFragment = fragment()
    changed: ContextFragment = replace(original, offset=3, text="defghi")
    match kind:
        case "version":
            changed = replace(changed, version_id=uuid4())
        case "locator":
            changed = replace(changed, locator=replace(changed.locator, path="another-source"))
        case "sha":
            changed = replace(changed, sha256="f" * 64)
        case "file":
            changed = replace(changed, file_id=uuid4())
        case "header":
            changed = replace(changed, table_header="different header")
        case "length":
            changed = replace(changed, total_length=99)
        case "overlap":
            changed = replace(changed, offset=2, text="WRONG")
        case "gap":
            changed = replace(changed, offset=4, text="efghi")
    with pytest.raises(StructuredGenerationFailure, match="evidence_invalid"):
        canonical_fragments((replace(original, text="abc"), changed))


@pytest.mark.parametrize(
    "changed_pin", ["file", "version", "sha", "locator", "missing_locator", "quote", "missing"]
)
def test_same_document_text_cannot_verify_requirement_with_incorrect_source_pin(
    changed_pin: str,
) -> None:
    source: ParsedDocument = document(
        uuid4(), "The independently named source requires an acknowledgement."
    )
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    match changed_pin:
        case "file":
            requirement.sources[0].file_id = uuid4()
        case "version":
            requirement.sources[0].version_id = uuid4()
        case "sha":
            requirement.sources[0].sha256 = "f" * 64
        case "locator":
            assert requirement.sources[0].locator is not None
            requirement.sources[0].locator.path = "another-source"
        case "quote":
            requirement.sources[0].quote = "An invented quotation"
        case "missing_locator":
            requirement.sources[0].locator = None
        case "missing":
            requirement.sources[0].fragment_id = str(uuid4())
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,), [requirement], [], [], PROFILE
    )
    assert len(context.payload.requirements[0].evidence) == 1
    assert context.payload.requirements[0].evidence[0].status == EvidenceStatus.UNVERIFIED
    assert context.payload.requirements[0].evidence[0].source_available == (changed_pin == "quote")
    assert context.payload.requirements[0].evidence[0].reason == (
        "quote_not_in_context" if changed_pin == "quote" else "source_not_verified_in_context"
    )
    # The saved candidate remains unchanged; only this context's verification is qualified.
    assert requirement.sources[0].status == EvidenceStatus.VERIFIED


def test_neighbors_are_not_borrowed_from_other_documents_or_versions() -> None:
    primary: ContextFragment = fragment()
    foreign: ContextFragment = replace(fragment(), text="not a continuation")
    previous_version: ContextFragment = replace(primary, fragment_id=uuid4(), version_id=uuid4())
    continuation: ContextFragment = replace(
        primary, fragment_id=uuid4(), text="authentic continuation"
    )
    assert not neighboring_fragments((foreign, primary, previous_version), (primary,))
    assert neighboring_fragments((primary, continuation, foreign), (primary,)) == (continuation,)
