from hashlib import sha256
from typing import Final
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.prompt_evidence import narrow_answer
from backend.test_helpers.saved_conflict_case import (
    conflict_budget,
    conflict_generator,
)
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    bind_clarification_selection,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    BoundOperationSelection,
    ExternalResult,
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)

PROFILE: Final = ModelProfile("test", StructuredMode.JSON_TEXT, 1048576, 16384, 512, 32768, False)
pytestmark: Final = pytest.mark.anyio


def operation_context(result: str, rule: str) -> ClarificationContext:
    cells: tuple[DocumentFragment, ...] = tuple(
        DocumentFragment(
            UUID(int=i + 10),
            text,
            SourceLocator(LocatorKind.TABLE_CELL, i, i, path=f"/table/1/row/2/cell/{i}"),
        )
        for i, text in enumerate(("Передача", "Акт готов", result), 1)
    )
    fragments: tuple[DocumentFragment, ...] = (
        *cells,
        DocumentFragment(UUID(int=14), rule, SourceLocator(LocatorKind.PARAGRAPH, 4, 4)),
    )
    body: str = "\n".join(f.text for f in fragments)
    document: ParsedDocument = ParsedDocument(
        UUID(int=1), UUID(int=2), sha256(body.encode()).hexdigest(), "documents-v1", body, fragments
    )
    requirements: list[RequirementView] = [referenced_requirement(document, f) for f in fragments]
    row: RequirementView = RequirementView(
        id=uuid4(),
        category="functional",
        original_text="\n".join(f.text for f in cells),
        normalized_text="\n".join(f.text for f in cells),
        sources=[r.sources[0] for r in requirements[:3]],
    )
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    return builder.build_fragments(
        builder.build((document,), requirements, [], [], PROFILE).part.fragments,
        [row, requirements[3]],
        [],
        [],
        PROFILE,
        pipeline_versions=current_extraction_pipeline_versions(),
    )


def external_selection(*rules: str) -> BoundOperationSelection:
    return BoundOperationSelection.model_validate(
        {
            "conflicts": [],
            "questions": [],
            "outcomes": [
                {
                    "requirement_id": "r0",
                    "result_kind": "external_result",
                    "reason": "Внешний результат",
                    "external": {
                        "event_fragment_id": "f0",
                        "result_fragment_id": "f2",
                        "language": "ru",
                        "gap_key": "transfer",
                        "pending_rule_ids": list(rules),
                    },
                }
            ],
        }
    )


@pytest.mark.parametrize("result", ["Архив получает номер акта.", "Архив регистрирует акт."])
def test_pending_choice_quotes_only_the_selected_result(result: str) -> None:
    context: ClarificationContext = operation_context(result, "Шлюз принимает сообщения.")
    assert context.payload.review_rows == ["r0"]
    (question,) = bind_clarification_selection(external_selection(), context).questions
    assert question.blocking
    assert question.basis == result
    assert result.removesuffix(".") in question.text
    assert result.removesuffix(".") in question.dependent_decision
    assert [e.quote for e in question.evidence] == ["Передача", "Акт готов", result]
    with pytest.raises(EvidenceValidationFailure, match="separate contingency"):
        bind_clarification_selection(external_selection("f2"), context)
    invalid: BoundOperationSelection = external_selection()
    external: ExternalResult | None = invalid.outcomes[0].external
    assert external
    external.result_fragment_id = "f3"
    with pytest.raises(EvidenceValidationFailure, match="in this row"):
        bind_clarification_selection(invalid, context)


def test_separate_contingency_can_settle_external_outcome() -> None:
    context: ClarificationContext = operation_context(
        "Архив получает номер акта.", "Если получение неизвестно, передача откладывается."
    )
    assert not bind_clarification_selection(external_selection("f3"), context).questions


@pytest.mark.parametrize(
    ("kind", "result"),
    [
        ("lookup", "Оператор видит доступные даты."),
        ("notification", "После подтверждения передачи архив получает уведомление."),
    ],
)
def test_non_external_row_creates_no_pending_choice(kind: str, result: str) -> None:
    context: ClarificationContext = operation_context(result, "Формат не определён.")
    selection: BoundOperationSelection = BoundOperationSelection.model_validate(
        {
            "conflicts": [],
            "questions": [],
            "outcomes": [
                {"requirement_id": "r0", "result_kind": kind, "reason": result, "external": None}
            ],
        }
    )
    assert not bind_clarification_selection(selection, context).questions


async def test_free_paraphrase_cannot_redefine_the_bound_result_before_review() -> None:
    context: ClarificationContext = operation_context(
        "Архив регистрирует акт.", "Шлюз принимает сообщения для архива."
    )
    model: ClarificationModel = ClarificationModel(narrow_answer(16))
    questions: list[ClarificationQuestion] = await ClarificationAgent(
        conflict_generator(model)
    ).clarify(context, conflict_budget())
    (question,) = questions
    assert question.basis == "Архив регистрирует акт."
    assert "Архив регистрирует акт" in question.text
    assert [s.quote for s in question.sources] == [
        "Передача",
        "Акт готов",
        "Архив регистрирует акт.",
    ]


def test_bound_result_does_not_hide_independent_choices_on_the_same_row() -> None:
    context: ClarificationContext = operation_context(
        "Архив регистрирует акт.", "Шлюз принимает сообщения для архива."
    )
    selection: BoundOperationSelection = BoundOperationSelection.model_validate_json(
        narrow_answer(16)
    )
    selection.questions.append(
        QuestionSelection(
            gap_key="permitted_sender",
            text="Кто вправе передать акт?",
            basis="Акт готов",
            dependent_decision="Ограничить круг отправителей",
            blocking=True,
            subject_fragment_ids=["f0", "f1", "f2"],
        )
    )
    assert [q.gap_key for q in bind_clarification_selection(selection, context).questions] == [
        "archive_registration_gap",
        "permitted_sender",
    ]
