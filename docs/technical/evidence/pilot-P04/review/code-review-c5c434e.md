# Независимое follow-up review P04 — c5c434e

**Request changes:** 2 новых Important/P2, Critical нет. Прежние **3 замечания закрыты** на `c5c434ee9c75cb5c11842eb70dd42f96f8baf411`: run/строка закреплены в canonical return, exact href tests обновлены и проходят.

| ID | Место | Подтверждённый дефект |
| --- | --- | --- |
| P04-CR-04 | `backend/.../clarification_review_models.py:25–42` | Текущий QuestionReviewVerdict принимает ответ без `relevance` и `blocking_justified`; decoder подставляет null. Новый review может не выполнить оба заявленных этапа без ошибки. Legacy имеет отдельный schema и не требует такого ослабления текущего контракта. |
| P04-CR-05 | `frontend/.../source-return-state.ts`; родитель `run-result.tsx:50` | Добавленный requirement запускает parent scrollIntoView после восстановления позиции. В Chromium сохранённый table top=250 становится372 на returning; строка выбрана правильно, положение потеряно. |

Первый defect воспроизводится [реальным decoder](followup-optional-classification.json). Второй — [browser script](scroll-repro.cjs), [точные stored offsets и native calls](scroll-repro.json), [лог](scroll-repro.log), [до](scroll-before.png) / [после](scroll-after.png). Это независимый компонентный fixture с настоящими React-компонентами, production CSS и Chromium; API фиксированы, LLM не используется. Для ясного nested scroll заданы высоты800/300. Outer stored offset57 сохраняется; отдельного дефекта outer scroll не заявляю.

Проверено:

- **73 targeted backend tests passed**, включая новые inventory/disposition, extraction agent, context budgets и legacy retry.
- **24 targeted UI tests passed**, включая два исправленных поведенческих возврата и exact href; [лог](followup-frontend.log).
- Legacy `RequirementsExtraction` и `SourceReviewVerdict` JSON schemas точно совпадают с `cd23897c`; current/exact P03 retry принимаются, `None` и все8 одиночных изменений версий отклоняются: [проверка](followup-legacy-compatibility.json).

Inventory теперь ловит непривязанный primary fragment. Это учёт идентификаторов, а не полнота всех условий: модель может перечислить содержательный fragment как non_requirement; после verify_result этот список не виден в PartResult/UI. Семантика требует настоящей независимой A/B/C сверки. Старый extract-5/schema1 и clarify-review-2 остаются отдельными путями; новых воспроизводимых дефектов pin/cache/budget/source identity здесь не найдено.

Implementer сообщил об исправлении CR-04 в `30f1e7c` и подготовке CR-05 с red→green регрессией. Эти новые изменения reviewer ещё не проверял; вывод привязан только к `c5c434e`.

[Machine-readable review](code-review-c5c434e.json). Прежний отчёт сохранён отдельно `code-review-0399972.json/md`. Платных вызовов, изменений tracked-файлов и full suite не было. Финальные Gemini A/B/C и 16 контрольных пунктов остаются отдельным этапом.
