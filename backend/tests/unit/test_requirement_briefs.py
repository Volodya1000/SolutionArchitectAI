from typing import Final

import pytest

from solution_architect_ai.application.internal.policies.requirement_briefs import (
    changed_conditions,
    concise_wording,
    protected_terms,
    source_wording,
)

_REQUEST: Final[str] = (
    "Когда клиент нажимает кнопку «Мой заказ», экран один раз вызывает сервис. "
    "Сервис ровно один раз запрашивает заказ. Для обоих вызовов синхронный GET /orders/31 "
    "по HTTPS, порт 443, без авторизации."
)


def test_remove_discourse_fillers_while_retaining_call_scope_and_multiplicity() -> None:
    original: str = (
        "Скажем так, в общем, когда клиент нажимает кнопку «Мой заказ», то в этот момент, "
        "то есть именно по нажатию этой кнопки, экран один раз вызывает сервис. "
        "Сервис, в свою очередь, ровно один раз запрашивает заказ. Для обоих вызовов синхронный "
        "GET /orders/31 по HTTPS, порт 443, без авторизации."
    )
    assert concise_wording(original) == _REQUEST


def test_condense_administrative_wording_without_dropping_data_path() -> None:
    original: str = (
        "Необходимо отметить, что склад осуществляет передачу данных в виде JSON "
        "\u0441 двумя полями, \u0430 именно itemCode и name. Сервис передаёт этот JSON "
        "клиенту без изменений."
    )
    assert concise_wording(original) == (
        "Склад передаёт данные в JSON \u0441 двумя полями itemCode и name. "
        "Сервис передаёт этот JSON клиенту без изменений."
    )


def test_keep_both_failures_verbatim_message_prohibitions_and_manual_retry() -> None:
    original: str = (
        "Если, скажем так, произошла ошибка или ответ пуст, то в этом случае экран показывает "
        "«Ошибка, скажем так, данных нет». Повторять запрос автоматически нельзя. "
        "Новое нажатие запускает весь процесс заново. Данные не сохраняются."
    )
    assert concise_wording(original) == (
        "Если произошла ошибка или ответ пуст, экран показывает «Ошибка, скажем так, данных нет». "
        "Повторять запрос автоматически нельзя. Новое нажатие запускает весь процесс заново. "
        "Данные не сохраняются."
    )


@pytest.mark.parametrize(
    "original",
    [
        "Данные хранятся не более 30 дней.",
        "По истечении срока сотрудник вправе отказаться.",
        "Кнопка «Теперь, в свою очередь, выполните вход» меняет состояние.",
        "Кнопка «Редактор» запускает макрос `Если, скажем так, выполнено`.",
        "Сейчас доступ ограничен.",
        "Запустить дважды. Запустить дважды.",
    ],
)
def test_skip_unnecessary_or_unsafe_rewrites(original: str) -> None:
    assert concise_wording(original) is None


@pytest.mark.parametrize(
    ("old", "new", "protected"),
    [
        ("один раз", "", "один"),
        ("обоих", "последующих", "обоих"),
        ("синхронный", "асинхронный", "синхронный"),
        ("443", "80", "443"),
        ("HTTPS", "HTTP", "HTTPS"),
        ("GET", "POST", "GET"),
        ("/orders/31", "/orders/32", "/orders/31"),
        ("без", "после", "без"),
        ("«Мой заказ»", "«Другое»", "«Мой заказ»"),
    ],
)
def test_changes_in_protected_values_require_correction(old: str, new: str, protected: str) -> None:
    assert protected in changed_conditions(_REQUEST, _REQUEST.replace(old, new, 1))


@pytest.mark.parametrize(
    ("source", "edited"),
    [
        ("Доступ без авторизации.", "Доступ без ограничений."),
        ("Аутентификация не нужна.", "Подпись не нужна."),
        ("Не менее четырёх запросов.", "Не менее пяти запросов."),
        ("Размер до 10 МБ.", "Размер до 10 КБ."),
        ("Хранить 10 рабочих дней.", "Хранить 10 дней."),
        ("Если хотя бы один вызов завершился ошибкой.", "Если один вызов завершился ошибкой."),
        ("Если сервер вернул пустой ответ.", "Если сервер вернул пустой код."),
        ("Клиент вызывает сервис оплаты.", "Клиент вызывает сервис доставки."),
        ("Клиент вызывает сервис.", "Клиент блокирует сервис."),
        ("Сервис передаёт JSON клиенту.", "Сервис искажает JSON клиенту."),
        ("Новое нажатие запускает процесс заново.", "Новое нажатие отменяет процесс заново."),
        ("Срок до 5 дней. Уведомить клиента.", "Срок до 5 дней…"),
        ("Показать 'Не удалось войти'.", "Показать 'Не удалось выйти'."),
    ],
)
def test_security_quantifiers_actions_and_complete_messages_must_survive(
    source: str, edited: str
) -> None:
    assert changed_conditions(source, edited)


def test_only_a_requirement_label_can_be_omitted_before_shortening() -> None:
    assert source_wording("R-12. Проверить ответ.") == "Проверить ответ."
    assert source_wording("HTTP-403 означает отказ.") == "HTTP-403 означает отказ."


def test_accept_a_manual_shorter_form_with_all_conditions_and_a_nominalized_action() -> None:
    assert (
        changed_conditions(
            "Важно отметить, что система хранит данные 30 дней.", "Срок хранения данных — 30 дней."
        )
        == []
    )


def test_preserve_json_fields_negation_disjunction_and_manual_restart() -> None:
    original: str = (
        "Сервис передаёт JSON без изменений. Два поля opensAt и closesAt. "
        "Если ошибка или ответ пуст, экран пишет «Нет». Автоповтор запрещён. "
        "Новое нажатие запускает процесс заново. Данные не сохраняются."
    )
    candidate: str = "Если ошибка, экран пишет «Нет». Данные сохраняются."
    changed: list[str] = changed_conditions(original, candidate)
    assert {"opensAt", "closesAt", "или", "не", "без", "запрещён", "заново"} <= set(changed)


@pytest.mark.parametrize(
    "edited",
    [
        "JSON передают клиенту без изменений.",
        "Клиенту передаёт JSON сервис без изменений.",
    ],
)
def test_losing_or_reordering_the_intermediary_is_flagged(edited: str) -> None:
    source: str = "Сервис передаёт исходный JSON клиенту без изменений."
    assert "сервис" in changed_conditions(source, edited)


_CALLS: Final[str] = (
    "Экран → Сервис расписания: GET /halls/17/hours по HTTPS, порт 8443. "
    "Сервис расписания → Каталог музея: GET /halls/17/hours по HTTPS, порт 443."
)


def test_technical_values_cannot_be_swapped_between_calls_with_identical_paths() -> None:
    shorter: str = _CALLS.replace(" по HTTPS, порт", " HTTPS")
    assert changed_conditions(_CALLS, shorter) == []
    swapped: str = shorter.replace(" 443.", " 8443.").replace(" 8443.", " 443.", 1)
    assert changed_conditions(_CALLS, swapped) == ["8443", "443"]


@pytest.mark.parametrize(
    ("original", "reordered"),
    [
        ("Заказ → Банк: POST /payment.", "Банк → Заказ: POST /payment."),
        ("Заказ → Банк: POST /payment.", "Заказ ← Банк: POST /payment."),
        ("Заказ -> Банк, порт 443.", "Банк -> Заказ, порт 443."),
        ("Клиент → «eShop»: HTTPS 443.", "Клиент → «eshop»: HTTPS 443."),
        ("Порт 443.", "Терминал → Шлюз: порт 443."),
        ("Сервис заказов → Банк: HTTPS 443.", "Сервис чеков → Банк: HTTPS 443."),
        ("Экран → Сервис: HTTPS 443.", "Экран → Сервис: 443 HTTPS."),
        ("«Архив» хранить 90 дней, «Счета» — 30 дней.", "«Счета» — 90 дней, «Архив» — 30 дней."),
        ("«День» — 1, «Ночь» — 2.", "«День» и «Ночь» — 1, 2."),
        ("Поля opensAt и closesAt.", "Поля closesAt и opensAt."),
        (
            "Терминал → Банк: GET /orders, HTTPS 443. Терминал → Архив: POST /log, HTTPS 8443.",
            "Терминал → Архив: GET /orders, HTTPS 443. Терминал → Банк: POST /log, HTTPS 8443.",
        ),
        (
            "При ошибке не сохранять JSON, при успехе сохранять JSON.",
            "При ошибке сохранять JSON, при успехе не сохранять JSON.",
        ),
        (
            "Экран вызывает сервис по HTTPS. Сервис передаёт JSON.",
            "Экран вызывает сервис. Сервис передаёт по HTTPS JSON.",
        ),
    ],
)
def test_values_retain_their_order_and_associated_subjects(original: str, reordered: str) -> None:
    assert changed_conditions(original, reordered)


def test_generation_receives_literals_and_values_interleaved_in_source_order() -> None:
    assert protected_terms("«Архив» хранить 90 дней, «Счета» — 30 дней.") == [
        "«Архив»",
        "90",
        "дней",
        "«Счета»",
        "30",
        "дней",
    ]


@pytest.mark.parametrize(
    ("source", "edited", "term"),
    [
        ("Срок 10 минут.", "Срок 10 дней.", "минут"),
        ("Ошибка или пустой ответ.", "Ошибка или ответ.", "пустой"),
        ("Новое нажатие начинает процесс заново.", "Начать заново.", "нажатие"),
        ("Сохранять данные нельзя.", "Данные нельзя.", "сохранять"),
    ],
)
def test_constraints_are_checked_even_when_numbers_still_match(
    source: str, edited: str, term: str
) -> None:
    assert term in changed_conditions(source, edited)


def test_manual_edit_can_inflect_a_count_without_changing_it_or_its_order() -> None:
    original: str = "Для одного музея требуется показ только одной карточки."
    assert not changed_conditions(original, "Для одного музея вывести только одну карточку.")
    assert changed_conditions(original, "Для одного музея вывести только карточку.")
    assert changed_conditions(original, "Для двух музеев вывести только одну карточку.")
    assert changed_conditions(original, "Для двух музеев вывести только две карточки.")


def test_repeated_prohibition_is_removed_only_for_same_action_and_manner() -> None:
    ban: str = "Повторять операцию автоматически нельзя"
    redundant: str = ban + ", то есть автоматических повторов быть не должно."
    assert concise_wording(redundant) == ban + "."
    assert concise_wording(redundant.replace("автоматических", "ручных")) is None
    assert concise_wording(redundant.replace("повторов", "платежей")) is None


def test_time_pair_retains_explicit_joint_timezone_and_skips_conflicting_zones() -> None:
    text: str = (
        "Диспетчер видит время отправления и время прибытия по Минску, то есть "
        "\u043e\u0431\u0430 значения указаны по минскому времени."
    )
    assert concise_wording(text) == (
        "Диспетчер видит время отправления и прибытия. \u041e\u0431\u0430 значения — по минскому времени."
    )
    conflict: str = text.replace("минскому", "самарскому")
    retained: str | None = concise_wording(conflict)
    assert retained is not None
    assert "по Минску" in retained
    assert "по самарскому времени" in retained
