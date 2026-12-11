from functools import partial
from uuid import uuid4

import pytest

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.conflict_assessment_agent import (
    validate_conflict_assessment,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.structured_response_validator import (
    validate_value,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)


def conflict_context() -> ClarificationContext:
    fragment: DocumentFragment = DocumentFragment(
        uuid4(), "private authentic source text", SourceLocator(LocatorKind.LINES, 1, 1)
    )
    document: ParsedDocument = ParsedDocument(
        uuid4(), uuid4(), "a" * 64, "test", fragment.text, (fragment,)
    )
    return ClarificationContextBuilder().build(
        (document,), [], [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 4096, 512)
    )


@pytest.mark.parametrize(
    ("fragment_id", "quote", "reason"),
    [
        ("f0", "private fabricated quote", "quote_not_in_context"),
        ("unknown", "private authentic source text", "fragment_not_in_context"),
    ],
)
def test_invalid_conflict_citation_reports_evidence_index_and_safe_reason(
    fragment_id: str, quote: str, reason: str
) -> None:
    context: ClarificationContext = conflict_context()
    verdict: ConflictAssessmentVerdict = ConflictAssessmentVerdict(
        status="refuted",
        reason="The conditions are compatible",
        evidence=[
            Evidence(fragment_id="f0", quote="private authentic source text"),
            Evidence(fragment_id=fragment_id, quote=quote),
        ],
    )

    with pytest.raises(StructuredGenerationFailure) as raised:
        validate_value(verdict, partial(validate_conflict_assessment, context=context))

    assert raised.value.reason == StructuredErrorCode.EVIDENCE_INVALID
    assert raised.value.diagnostic == f"evidence.1: {reason}"
    assert raised.value.retryable
    assert "private" not in raised.value.diagnostic


def test_authentic_conflict_citation_can_refute_candidate() -> None:
    context: ClarificationContext = conflict_context()
    verdict: ConflictAssessmentVerdict = ConflictAssessmentVerdict(
        status="refuted",
        reason="The conditions are compatible",
        evidence=[Evidence(fragment_id="f0", quote="private authentic source text")],
    )

    assert (
        validate_value(verdict, partial(validate_conflict_assessment, context=context)) == verdict
    )
