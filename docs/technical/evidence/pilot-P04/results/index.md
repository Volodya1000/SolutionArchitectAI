# Журнал экспериментов P04

Все вызовы ниже — настоящая `gemini-3.1-flash-lite`. Неудачи сохранены.

| Серия | Версия | A | B | C |
| --- | --- | --- | --- | --- |
| Baseline | [main после #79](baseline-version.json) | [A](baseline-A.json) | [B](baseline-B.json) | [C](baseline-C.json) |
| Кандидат 1 | [0399972](candidate-1-version.json) | [rate_limited](candidate-1-A.json) | [пропуски и лишние вопросы](candidate-1-B.json) | [необоснованные блокировки](candidate-1-C.json) |
| Кандидат 2 | [c5c434e](candidate-2-version.json) | Не запускался после дефектов B/C | [evidence_invalid](candidate-2-B.json) | [evidence_invalid](candidate-2-C.json) |

[Независимая декомпозиция baseline: 92 условия](independent-baseline-review.json).
Количество кандидатов само по себе не считается оценкой качества.
