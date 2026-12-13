from dataclasses import replace
from typing import Final
from uuid import uuid4

import pytest

from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    map_review_selection,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    QuestionReviewSelection,
    QuestionReviewVerdict,
)
from solution_architect_ai.domain.documents import ParsedDocument

TEXT: Final[str] = "An existing directory accepts secure read-only requests."


@pytest.mark.parametrize("identifier", ["f0", "f99"])
def test_review_selection_binds_only_available_authentic_fragment_text(identifier: str) -> None:
    source: ParsedDocument = document(uuid4(), TEXT)
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 2048),
    )
    selection: QuestionReviewSelection = QuestionReviewSelection(
        resolved=True,
        reason="The source establishes the interface",
        relevance="already_answered",
        blocking_justified=False,
        evidence_fragment_ids=[identifier],
    )
    if identifier == "f99":
        with pytest.raises(ValueError, match="unavailable review fragment"):
            map_review_selection(selection, context)
    else:
        verdict: QuestionReviewVerdict = map_review_selection(selection, context)
        assert [(item.fragment_id, item.quote) for item in verdict.evidence] == [
            (str(source.fragments[0].fragment_id), TEXT)
        ]
        assert verdict.resolved
        assert verdict.unnecessary
        assert not verdict.blocking_justified


def test_long_source_is_not_truncated_and_its_tail_can_be_selected() -> None:
    text: str = "A" * 9000 + " A mandatory rule at the end."
    source: ParsedDocument = document(uuid4(), text)
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 32000, 2048),
    )
    bindings: dict[str, ContextFragment] = review_source_bindings(context)
    assert list(bindings) == ["f0:0", "f0:8000"]
    assert "".join(item.text for item in bindings.values()) == text
    assert [item.offset for item in bindings.values()] == [0, 8000]
    selection: QuestionReviewSelection = QuestionReviewSelection(
        resolved=True,
        reason="The tail contains the rule",
        relevance="already_answered",
        blocking_justified=False,
        evidence_fragment_ids=["f0:8000"],
    )
    verdict: QuestionReviewVerdict = map_review_selection(selection, context)
    assert [(item.fragment_id, item.quote) for item in verdict.evidence] == [
        (str(source.fragments[0].fragment_id), text[8000:])
    ]


def test_two_context_slices_of_one_physical_fragment_keep_distinct_alias_bindings() -> None:
    source: ParsedDocument = document(uuid4(), TEXT)
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 2048),
    )
    fragment: ContextFragment = context.part.fragments[0]
    context = replace(
        context,
        part=replace(
            context.part,
            fragments=(
                replace(fragment, text="First rule.", offset=0),
                replace(fragment, text="Second rule.", offset=11),
            ),
        ),
    )
    selection: QuestionReviewSelection = QuestionReviewSelection(
        resolved=True,
        reason="The first rule answers it",
        relevance="already_answered",
        blocking_justified=False,
        evidence_fragment_ids=["f0"],
    )
    assert map_review_selection(selection, context).evidence[0].quote == "First rule."
