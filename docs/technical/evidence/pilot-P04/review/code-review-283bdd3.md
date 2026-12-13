# Независимое code review P04 — 283bdd3

**Request changes.** CR06 закрыт, CR07 исправлен для одиночного C, но остаётся для нескольких документов. Новый CR08 блокирует реальный A ещё до модели.

| ID | Приоритет | Результат |
| --- | --- | --- |
| CR08 | Important/P1 | Planner.render снова сериализует original_text/candidate_quote. На сохранённых A55/189 actual planner падает context_too_large / clarification_primary_ownership_exceeds_context. Counterfactual, меняющий только render, даёт21 окно с полным189 primary coverage и без дублей. Actual21 окон не выдаёт. |
| CR07 | Important/P2 | Current answer context в многодокументном входе имеет5 окон; первые4 теряют Q/decision из-за file filter. review_answers всё равно отправляет их модели. Истощение corrections до актуального окна остаётся возможным. |

[Замер A без модели](head283-A-window-measurement.json), [скрипт](measure_A_windows.py). [Окна ответа](head283-answer-windows.json), [скрипт](check_answer_windows.py). Model stub запрещает любые вызовы; фактически0.

CR06 проверен независимо:9841 символ→8000+1841, полный текст и хвост сохранены, selected tail и второй slice одного physical fragment проходят authentic source validation. [Доказательство](head283-bindings-proof.json). Лимиты не увеличены, неизвестные IDs не отбрасываются.

Целевые проверки: **41 passed /1 failed**. Красный существующий `test_source_cross_check_packs_sources_without_repeating_candidate_registry` подтверждает CR08. Проверены bounded bindings, answer context, linked conflict rules, historical/current projection, inventory и source identity. `git diff --check` проходит. Table data нельзя объявлять metadata; для prose по-прежнему нужна реальная семантическая проверка. Старые P03 prompt/schema/projection ветви остаются закреплёнными.

Полная отрицательная final4 матрица теперь готова: [все92 условия](semantic-review-final4-ABC.json), [кратко](semantic-review-final4-ABC.md). Покрытие12/16 не означает готовность: A failed/rate_limited иимеет false gaps/4 unverified quotes/ошибочный duplicate/потерю VIEW-01; B/C пропуски сохраняются. Final5 этим отчётом ещё не оценён.

[Machine-readable code review](code-review-283bdd3.json). Платных вызовов/full suite/изменений tracked-файлов reviewer не было.
