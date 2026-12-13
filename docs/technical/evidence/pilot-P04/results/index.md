# Журнал экспериментов P04

Все анализы ниже — настоящая `gemini-3.1-flash-lite`, один и тот же профиль
12288/6912, прежние retries/timeouts/budget. Fake-регрессии сюда не включены.
Первый terminal результат каждой попытки сохранялся, включая ошибки. Labels
внутри ранних JSON сохраняют исходное имя команды; имена файлов обозначают фазу.

| Серия | Версия | A | B | C | Причина следующей попытки |
| --- | --- | --- | --- | --- | --- |
| Baseline | [main после #79](baseline-version.json) | [evidence_invalid](baseline-A.json) | [waiting](baseline-B.json) | [waiting](baseline-C.json) | Unknown dependent IDs, потерянные условия, ложные вопросы |
| Кандидат 1 | [0399972](candidate-1-version.json) | [rate_limited](candidate-1-A.json) | [пропуски](candidate-1-B.json) | [ложные blockers](candidate-1-C.json) | Пропущены scope exclusions и guards, review пропускает лишние вопросы |
| Кандидат 2 | [c5c434e](candidate-2-version.json) | Не запускался после B/C | [evidence_invalid](candidate-2-B.json) | [evidence_invalid](candidate-2-C.json) | Review соединяет quotes разных физических строк; metadata IDs ошибочны |
| Кандидат 3 | [30f1e7c](candidate-3-version.json) | Не запускался | [evidence_invalid](candidate-3-B.json) | Не запускался | Прямое указание same-fragment не предотвратило glued quote; переход review к выбору IDs |
| Кандидат 4 | [1313a6b](candidate-4-version.json) | [rate_limited](candidate-4-A.json) | [completed с потерями](candidate-4-B.json) | [лишний вопрос](candidate-4-C.json) | Табличные предусловия, active answer теряется в окне; закрытые вопросы/проекция |
| Кандидат 5 | [283bdd3](candidate-5-version.json) | Не запускался | Не запускался | [context_too_large](candidate-5-C.json) | Planner.render возвращал полный payload после compact build |
| Кандидат 6 | [полный SHA](candidate-6-version.json) | [evidence_invalid](candidate-6-A.json) | [лишние вопросы](candidate-6-B.json) | [waiting](candidate-6-C.json) | Необязательный inventory, непрозрачный источник; B trace attribution отмечен отдельно |
| Кандидат 7 | [8e50999](candidate-7-version.json) | [schema_invalid](candidate-7-A.json) | [completed с лишними policy Q](candidate-7-B.json) | [лишний blocker](candidate-7-C.json) | Явный список primary aliases; common behavior не пропадает при parameter conflict |
| Итог primary8 | [8750a10](final-version.json) | [evidence_invalid](final-A.json) | [ложные blockers](final-B.json) | [2 нужных Q](final-C.json) | Основная оценка; не заменяется лучшими кусками предыдущих серий |
| Независимый повтор | Тот же backend, UI 80bcd26 | [evidence_invalid](repeat-A.json) | [completed](repeat-B.json) | [вернулся expiry blocker](repeat-C.json) | Оценка устойчивости, не подбор успешной генерации |
| B3, новая редакция | Тот же код | — | [rate_limited после извлечения 3 секунд](B3.json) | — | Проверка версии/истории, одна попытка |
| C, та же редакция и решения | Тот же код | — | — | [rate_limited до извлечения](C-same-version.json) | Проверка повторного анализа, одна попытка; критерий остался открыт |

[Независимая декомпозиция baseline](independent-baseline-review.json),
[primary](../review/semantic-review-primary8-ABC.json),
[repeat](../review/semantic-review-repeat8-ABC.json),
[устойчивость](../review/semantic-review-stability.md),
[B3/same-version C](../review/variant-review.md).

Всего 27 анализов / 318 инструментированных вызовов; 12 не вернули usage.
К этому отдельно относятся answer-review traces кандидата 4 (3 вызова),
кандидата 6 (1) и итогового C (1). Это счётчик приложенных экспериментов,
не счёт поставщика и не расход обычного fake CI. Подробности по schema,
tokens и времени каждого этапа: [measurements.json](measurements.json).
[Бюджет и суммарные 323 вызова приложенных traces](experiment-ledger.json).

Полный цикл human answer сохранён отдельно, без ретроспективной подмены initial
результата: [C4 conflict](candidate-4-C-answer-conflict.json),
[C4 warehouse](candidate-4-C-answer-warehouse.json),
[его неудачный review](candidate-4-C-answer-review-trace.json),
[C6](candidate-6-C-answer-conflict.json),
[итоговый ответ](C-answer-conflict.json), [второй ответ/продолжение](C-answer-warehouse.json),
[settled до restart](C-before-restart.json), [после](C-after-restart.json).
Для кандидата 6 короткое пересечение trace документировано в
[attribution](candidate-6-trace-attribution.json); исходный trace не редактировался.
Primary8, repeat, B3 и same-version C запускались строго последовательно.
