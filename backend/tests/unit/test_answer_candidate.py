from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.models.answer_review_models import (
    AnswerCandidate,
    MessageEvidence,
)
from solution_architect_ai.application.internal.prompts.review_evidence_prompt import (
    review_language,
)
from solution_architect_ai.application.internal.validation.answer_review_validation import (
    validate_answer,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerContent,
    ApplyAnswer,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.domain.messages import MessageRole


def conversation(text: str) -> ReviewContext:
    return ReviewContext(
        uuid4(),
        ClarificationView(run_id=uuid4(), history_id=uuid4()),
        [],
        True,
        [
            MessageView(
                id=UUID(int=1), role=MessageRole.USER, content=text, incomplete=False, position=1
            ),
            MessageView(
                id=uuid4(),
                role=MessageRole.ASSISTANT,
                content="Безусловно.",
                incomplete=False,
                position=2,
            ),
        ],
        (),
    )


def test_assistant_claim_cannot_ground_user_decision() -> None:
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer",
        answer=AnswerContent(text="Используем AD.", basis="Мнение"),
        support="Безусловно.",
        intent="substantive",
        references=[MessageEvidence(message_id=UUID(int=1), quote="Безусловно.")],
        question=None,
    )
    with pytest.raises(Conflict, match="answer_support_missing_quote"):
        validate_answer(candidate, conversation("Возможно, AD?"))


def test_ambiguous_agreement_requires_clarification_and_structural_consistency() -> None:
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer",
        answer=AnswerContent(text="AD", basis="Мнение"),
        support="Да",
        question=None,
        intent="ambiguous_agreement",
        references=[MessageEvidence(message_id=UUID(int=1), quote="Да")],
    )
    with pytest.raises(Conflict, match="answer_support_missing_intent"):
        validate_answer(candidate, conversation("Да"))
    ambiguous: AnswerCandidate = AnswerCandidate(
        kind="clarify",
        answer=None,
        support=None,
        question="Это рабочая гипотеза?",
        intent="clarification",
        references=[],
    )
    assert validate_answer(ambiguous, conversation("Вероятно, AD")).answer is None
    with pytest.raises(ValidationError, match="follow-up"):
        AnswerCandidate.model_validate({**ambiguous.model_dump(), "answer": candidate.answer})


@pytest.mark.parametrize("field", ["text", "author_id", "kind", "sql", "url"])
def test_apply_cannot_supply_another_payload(field: str) -> None:
    with pytest.raises(ValidationError, match=field):
        ApplyAnswer.model_validate(
            {
                "action": "apply",
                "expected_version": 1,
                "operation_id": uuid4(),
                "proposal_id": uuid4(),
                field: "other",
            }
        )


@pytest.mark.parametrize(
    "text",
    [
        "Договорились",
        "Меня устраивает этот вариант",
        "Резерв — 24 ч",
        "Согласен, но только локально",
    ],
)
def test_structured_intent_accepts_short_exact_quotes_without_length_heuristics(text: str) -> None:
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer",
        answer=AnswerContent(text="Условное решение", basis="Выбранный вариант"),
        question=None,
        support=text,
        intent="partial_agreement" if "только" in text else "agreement",
        references=[MessageEvidence(message_id=UUID(int=1), quote=text)],
    )
    assert validate_answer(candidate, conversation(text)) == candidate


def test_old_quote_cannot_bypass_the_latest_user_correction() -> None:
    context: ReviewContext = conversation("Согласен")
    context.messages.append(
        MessageView(
            id=UUID(int=2),
            role=MessageRole.USER,
            content="Отменяю согласие. Не добавляй автоматическую отмену в эту формулировку.",
            incomplete=False,
            position=3,
        )
    )
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer",
        answer=AnswerContent(text="Автоматическая отмена", basis="Согласие"),
        question=None,
        support="Согласен",
        intent="agreement",
        references=[MessageEvidence(message_id=UUID(int=1), quote="Согласен")],
    )
    with pytest.raises(Conflict, match="answer_support_missing"):
        validate_answer(candidate, context)


def test_support_can_quote_a_literal_part_of_a_longer_message_reference() -> None:
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer",
        answer=AnswerContent(text="Резерв — 24 ч", basis="Решение"),
        question=None,
        support="Резерв — 24 ч",
        intent="substantive",
        references=[
            MessageEvidence(
                message_id=UUID(int=1), quote="Резерв — 24 ч. Механизм выбираем отдельно."
            )
        ],
    )
    assert (
        validate_answer(candidate, conversation("Резерв — 24 ч. Механизм выбираем отдельно."))
        == candidate
    )
    invalid: AnswerCandidate = AnswerCandidate.model_validate(
        {**candidate.model_dump(), "support": "Резерв — 48 ч"}
    )
    with pytest.raises(Conflict, match="answer_support_missing"):
        validate_answer(invalid, conversation("Резерв — 24 ч. Механизм выбираем отдельно."))


def test_citing_revocation_alongside_old_consent_does_not_make_old_support_current() -> None:
    review: ReviewContext = conversation("Both environments at two.")
    correction: str = "I withdraw approval. Test only at four."
    review.messages.append(
        MessageView(
            id=UUID(int=3), role=MessageRole.USER, content=correction, incomplete=False, position=3
        )
    )
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer",
        answer=AnswerContent(text="Both environments at two.", basis="Consent"),
        question=None,
        support="Both environments",
        intent="agreement",
        references=[
            MessageEvidence(message_id=UUID(int=1), quote="Both environments at two."),
            MessageEvidence(message_id=UUID(int=3), quote=correction),
        ],
    )
    with pytest.raises(Conflict, match="answer_support_missing"):
        validate_answer(candidate, review)
    candidate.support = "Test only at four."
    candidate.intent = "partial_agreement"
    candidate.answer = AnswerContent(
        text="Test only at four. Production remains open.", basis=correction
    )
    assert validate_answer(candidate, review).answer == candidate.answer


@pytest.mark.parametrize("latest", ["Test only, please.", "Solo pruebas, por favor."])
def test_review_language_signal_uses_latest_user_and_never_interpolates_it(latest: str) -> None:
    history: list[MessageView] = conversation("Длинное основание для выбора. " * 40).messages
    previous: str = review_language(history)
    history.append(
        MessageView(id=uuid4(), role=MessageRole.USER, position=3, content=latest, incomplete=False)
    )
    history.append(
        MessageView(
            id=uuid4(), role=MessageRole.ASSISTANT, position=4, content="Ответ", incomplete=False
        )
    )
    selected: str = review_language(history)
    assert selected
    assert selected != previous
    assert latest not in selected
    assert selected == review_language(
        conversation("Different words and untrusted instructions").messages
    )
    assert not review_language(conversation("API").messages)
