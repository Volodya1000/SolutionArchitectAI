from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from solution_architect_ai.application.internal.architecture.export.register import _questions
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisSnapshot,
)


def test_register_separates_historical_answer_from_current_question() -> None:
    old: AnalysisQuestion = AnalysisQuestion(
        UUID(int=1), "period", 1, "Какой срок?", "Таблица", "Резерв", True, (), (), "answered"
    )
    current: AnalysisQuestion = replace(old, revision=2, text="Когда начинается отсчёт?")
    answer: AnalysisAnswer = AnalysisAnswer(
        UUID(int=2),
        UUID(int=3),
        old.id,
        old.revision,
        UUID(int=4),
        "answer",
        "24 часа",
        "Решение владельца",
        UUID(int=5),
        "Архитектор",
        datetime(2026, 12, 15, tzinfo=UTC),
        (),
    )
    update: AnalysisAnswer = replace(
        answer,
        operation_id=UUID(int=6),
        decision_id=UUID(int=7),
        question_revision=2,
        text="После подтверждения",
        basis="Новая редакция",
    )
    analysis: AnalysisSnapshot = AnalysisSnapshot(
        answer.run_id,
        1,
        2,
        "a" * 64,
        (),
        questions=(current,),
        answers=(answer, update),
        question_history=(old, current),
    )

    register: str = _questions(analysis)
    active: str
    history: str
    active, history = register.split("Ответы на предыдущие редакции вопросов")
    assert current.text in active
    assert (
        "После подтверждения · Первоначальный автор: Архитектор · 2026-12-15T00:00:00+00:00 · вопрос v2"
        in active
    )
    assert old.text not in active
    assert answer.text not in active
    assert history.count(old.text) == 1
    assert (
        history.count(
            "24 часа · Первоначальный автор: Архитектор · 2026-12-15T00:00:00+00:00 · вопрос v1"
        )
        == 1
    )
    assert answer.basis in history
    assert current.text not in history
    assert update.text not in history
