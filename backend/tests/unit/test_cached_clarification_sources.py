from dataclasses import replace
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.context.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.clarification_models import ClarificationQuestion
from solution_architect_ai.application.models.extraction_models import RequirementView
from solution_architect_ai.application.models.structured_models import ModelProfile, StructuredMode
from solution_architect_ai.application.workflows.clarification_review_cache import (
    validate_cached_questions,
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
