from typing import Final
from uuid import uuid4

import pytest

from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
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
        assert [(item.fragment_id, item.quote) for item in verdict.evidence] == [("f0", TEXT)]
        assert verdict.resolved
        assert verdict.unnecessary
        assert not verdict.blocking_justified
