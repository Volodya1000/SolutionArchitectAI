from uuid import uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.agents.answer_agent import AnswerCandidate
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
                id=uuid4(), role=MessageRole.USER, content=text, incomplete=False, position=1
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
        question=None,
    )
    with pytest.raises(Conflict, match="answer_support_missing"):
        candidate.grounded(conversation("Возможно, AD?"))


def test_confirmation_alone_and_ambiguous_assumption_do_not_create_answers() -> None:
    candidate: AnswerCandidate = AnswerCandidate(
        kind="answer", answer=AnswerContent(text="AD", basis="Мнение"), support="Да", question=None
    )
    assert candidate.grounded(conversation("Да")).answer is None
    ambiguous: AnswerCandidate = AnswerCandidate(
        kind="clarify", answer=None, support=None, question="Это рабочая гипотеза?"
    )
    assert ambiguous.grounded(conversation("Вероятно, AD")).answer is None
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
