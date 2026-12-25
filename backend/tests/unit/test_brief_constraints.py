"""A shorter display label must not silently alter a testable contract."""

import pytest

from solution_architect_ai.application.internal.policies.requirement_briefs import (
    changed_conditions,
    concise_wording,
)


@pytest.mark.parametrize(
    ("original", "unsafe"),
    [
        ("Ждать ответа 5 \u0441.", "Ждать ответа 5 ч."),
        ("Выгрузка за 30мин.", "Выгрузка за 30\u0441ек."),
        ("Интервал 30\u00a0мин.", "Интервал 30."),
        ("Размер до 10\u041cБ.", "Размер до 10\u041aБ."),
        ("Длительность максимум 3,5 \u0441.", "Длительность минимум 3,5 \u0441."),
        ("Ждать не дольше 5 секунд.", "Ждать не меньше 5 секунд."),
        ("Вернуть в течение 2 часов.", "Вернуть через 2 часа."),
        ("Отдать к 18:00 по Москве.", "Отдать в 18:00 по Москве."),
        ("Отдавать ежедневно, за исключением среды.", "Отдавать ежедневно."),
        ("Пускать всех, кроме гостей.", "Пускать всех, кроме детей."),
        ("Пускать всех, исключая гостей.", "Пускать всех."),
        ("Банк вызывает биллинг.", "Биллинг вызывает банк."),
        ("Заказы обращаются к оплате.", "Оплата обращается к заказам."),
        ("Планировщик передаёт поручение в архив.", "Архив передаёт поручение планировщику."),
        ("Получать выгрузку из кассы.", "Получать выгрузку из банка."),
        ("Экран вызывает сервис по HTTPS:443.", "Экран вызывает сервис по HTTP:443."),
    ],
)
def test_even_manual_shortening_preserves_limits_exceptions_and_direction(
    original: str, unsafe: str
) -> None:
    assert changed_conditions(f"Важно отметить, что {original}", unsafe)


@pytest.mark.parametrize(
    "contract",
    [
        "Банк вызывает кассу по HTTPS, порт 443.",
        "Доступ для всех, кроме гостей.",
        "Результат к 18:00 по Москве.",
        "Ответ в течение 3,5 \u0441.",
    ],
)
def test_can_drop_fillers_without_losing_constraints(contract: str) -> None:
    assert concise_wording(f"Важно отметить, что {contract}") == contract
