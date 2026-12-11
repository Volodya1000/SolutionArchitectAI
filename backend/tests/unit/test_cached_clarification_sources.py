from dataclasses import replace
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_cache import (
    validate_cached_questions,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import LocatorKind, ParsedDocument, SourceLocator


@pytest.fixture(name="cached_question")
def cached_question_fixture() -> tuple[ClarificationContext, ClarificationQuestion]:
    source: ParsedDocument = document(uuid4())
    source = replace(
        source,
        fragments=(
            source.fragments[0],
            replace(
                source.fragments[0],
                fragment_id=uuid4(),
                locator=SourceLocator(LocatorKind.LINES, 3, 3),
            ),
        ),
    )
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 4800, 512, 128),
    )
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="retention",
        text="Какой срок?",
        basis="Нет срока",
        dependent_decision="Хранилище",
        blocking=True,
        requirement_ids=[requirement.id],
        sources=requirement.sources,
    )
    return context, question


def test_cached_duplicate_text_uses_exact_fragment(
    cached_question: tuple[ClarificationContext, ClarificationQuestion],
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = cached_question
    validate_cached_questions([question], context)


@pytest.mark.parametrize(
    "field", ["file_id", "version_id", "sha256", "fragment_id", "quote", "locator"]
)
def test_cached_source_rejects_changed_identity_quote_or_locator(
    cached_question: tuple[ClarificationContext, ClarificationQuestion],
    field: str,
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = cached_question
    question.sources[0] = question.sources[0].model_copy(
        update={field: None if field == "locator" else "invalid"}
    )
    with pytest.raises(StoredExtractionCorrupt):
        validate_cached_questions([question], context)


@pytest.mark.parametrize("damage", ["none", "gap", "quote", "fragment_id"])
def test_cached_quote_crosses_only_contiguous_parts_of_the_same_fragment(
    cached_question: tuple[ClarificationContext, ClarificationQuestion], damage: str
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = cached_question
    original: ContextFragment = context.part.fragments[0]
    # The full quote exists in a different fragment too; it cannot repair a gap
    # or missing content in the source identified by the question.
    tail: ContextFragment = replace(original, text=original.text[7:], offset=7)
    if damage == "gap":
        tail = replace(tail, offset=8)
    elif damage == "quote":
        tail = replace(tail, text="Повреждённая цитата")
    elif damage == "fragment_id":
        tail = replace(tail, fragment_id=uuid4())
    context = replace(
        context,
        all_fragments=(tail, context.part.fragments[1], replace(original, text=original.text[:7])),
    )
    if damage == "none":
        validate_cached_questions([question], context)
    else:
        with pytest.raises(StoredExtractionCorrupt):
            validate_cached_questions([question], context)
