"""Saved reviews cannot simultaneously demand a blocker and assign it to design."""

import json
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    AuthorityDecisionReviewSelection,
    DecisionAssessmentSelection,
)
from solution_architect_ai.application.internal.validation.decision_review import bind_need_proofs
from solution_architect_ai.application.internal.validation.structured_response_validator import (
    validate_value,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    ReviewedQuestionDecision,
)

SAVED: Final[Path] = (
    Path(__file__).parents[3] / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results"
)


@pytest.mark.parametrize(
    ("label", "ordinal"), [("compact-primary-B", 13), ("compact-primary-C", 5)]
)
def test_saved_blocking_dependency_requires_a_consistent_authority(
    label: str, ordinal: int
) -> None:
    raw: dict[str, object] = json.loads((SAVED / f"{label}-a00f45a.json").read_text())
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    response: AuthorityDecisionReviewSelection = (
        AuthorityDecisionReviewSelection.model_validate_json(
            TypeAdapter(str).validate_python(traces[-1]["response"])
        )
    )
    payload: SourceReviewPayload = SourceReviewPayload.model_validate_json(
        TypeAdapter(list[str]).validate_python(traces[-1]["messages"])[1]
    )
    run: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(raw["run"])
    requirements: list[RequirementView] = TypeAdapter(list[RequirementView]).validate_python(
        run["requirements"]
    )
    assert len(response.decisions) == len(response.needs) == 1
    assessment: DecisionAssessmentSelection = response.decisions[0]
    quote: str = next(
        source.text
        for source in payload.fragments
        if source.fragment_id == assessment.decision.subject_fragment_ids[0]
    )
    matches: list[tuple[RequirementView, SourceRef]] = [
        (req, source)
        for req in requirements[ordinal - 1 : ordinal]
        for source in req.sources
        if quote in source.quote or source.quote in quote
    ]
    assert len(matches) == 1
    pin: SourceRef = matches[0][1]
    review: ReviewedQuestionDecision = ReviewedQuestionDecision(
        component_index=assessment.component_index,
        question=ClarificationQuestion(
            id=uuid4(),
            gap_key=assessment.decision.gap_key,
            text=assessment.decision.text,
            basis=assessment.decision.basis,
            dependent_decision=assessment.decision.dependent_decision,
            blocking=True,
            requirement_ids=[matches[0][0].id],
            sources=[pin],
        ),
        in_scope=assessment.in_scope,
        premise_supported=assessment.premise_supported,
        answer_present=assessment.answer_present,
        design_dependency=assessment.design_dependency,
        reason=assessment.reason,
        sources=[pin],
    )
    assert review.in_scope
    assert review.premise_supported
    assert not review.answer_present
    assert review.design_dependency == "blocking"
    assert response.needs[0].authority == "architect"
    with pytest.raises(ValueError, match=r"dependency.*authority"):
        bind_need_proofs([review], response.needs)
    with pytest.raises(StructuredGenerationFailure) as caught:
        validate_value(response, lambda value: bind_need_proofs([review], value.needs))
    assert caught.value.reason == StructuredErrorCode.SCHEMA_INVALID
    assert caught.value.diagnostic is not None
    assert caught.value.diagnostic.startswith(
        "decisions: inconsistent design dependency and authority"
    )
    assert caught.value.source is None
    assert caught.value.payload_json == response.model_dump_json()
