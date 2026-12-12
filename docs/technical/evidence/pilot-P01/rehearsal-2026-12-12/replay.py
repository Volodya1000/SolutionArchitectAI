"""Replay the observed clarification failure offline; never call a model."""

import json
from pathlib import Path
from typing import Final
from uuid import NAMESPACE_URL, UUID, uuid5

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ClarificationPayload,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    validate_clarifications,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

ROOT: Final[Path] = Path(__file__).parent
CASE: Final[dict[str, object]] = json.loads((ROOT / "controlled-case.json").read_text())
PAYLOAD: Final[ClarificationPayload] = ClarificationPayload.model_validate(
    CASE["context"]
)
RESPONSE: Final[ClarificationSet] = ClarificationSet.model_validate(CASE["response"])
FILE_ID: Final[UUID] = uuid5(NAMESPACE_URL, "p01-replay-file")
VERSION_ID: Final[UUID] = uuid5(NAMESPACE_URL, "p01-replay-version")
FRAGMENTS: Final[tuple[ContextFragment, ...]] = tuple(
    ContextFragment(
        file_id=FILE_ID,
        version_id=VERSION_ID,
        sha256="a" * 64,
        fragment_id=uuid5(NAMESPACE_URL, source.fragment_id),
        locator=SourceLocator(LocatorKind.LINES, index + 1, index + 1),
        text=source.text,
        offset=0,
    )
    for index, source in enumerate(PAYLOAD.fragments)
)
CONTEXT: Final[ClarificationContext] = ClarificationContext(
    part=ContextPart("p01-observed-window", FRAGMENTS, (), 0),
    requirement_ids=frozenset(requirement.id for requirement in PAYLOAD.requirements),
    history=(),
    profile=ModelProfile("offline-control", StructuredMode.JSON_TEXT, 12288, 6912),
    source_aliases={
        source.fragment_id: str(fragment.fragment_id)
        for source, fragment in zip(PAYLOAD.fragments, FRAGMENTS, strict=True)
    },
    requirement_aliases={},
    requirements=(),
    payload=PAYLOAD,
)

try:
    validate_clarifications(RESPONSE, CONTEXT)
except EvidenceValidationFailure as failure:
    assert failure.field_path == "questions.0.evidence.0"
    assert failure.reason == "quote_not_in_context"
else:
    raise AssertionError("The observed stitched quote was accepted")

# A separate positive control replaces evidence with the literal named fragment.
# This does not repair the live response or claim that either question is useful.
corrected: dict[str, object] = RESPONSE.model_dump()
sources: dict[str, str] = {
    source.fragment_id: source.text for source in PAYLOAD.fragments
}
questions: list[dict[str, object]] = []
for question in RESPONSE.questions:
    value: dict[str, object] = question.model_dump()
    value["evidence"] = [
        {"fragment_id": evidence.fragment_id, "quote": sources[evidence.fragment_id]}
        for evidence in question.evidence
    ]
    questions.append(value)
corrected["questions"] = questions
validate_clarifications(ClarificationSet.model_validate(corrected), CONTEXT)
print(
    json.dumps(
        {
            "negative": "questions.0.evidence.0: quote_not_in_context",
            "positive": "same aliases and questions, literal named-fragment evidence accepted",
            "external_calls": 0,
            "semantic_acceptance": False,
            "identity": "synthetic pins; exact observed window text and model response",
        },
        ensure_ascii=False,
        indent=2,
    )
)
