# Независимое code review P04 — 1313a6b

**Request changes:** прежние CR01–05 закрыты, обнаружены2 новых Important. Проверен `1313a6b7142ffe96773591c34471da9c68a80651` относительно предыдущего кандидата и базы `cd23897c`.

- **CR06 / P2:** mapper source selection всегда делает Evidence.quote из всего fragment.text, а лимит8000. Настоящий request planner оставляет9841-символьный фрагмент в одном допустимом окне, затем mapper падает string_too_long. IDs-only schema не даёт выбрать короткий substring. [Репро](head1313-long-fragment.json); actual model calls0. Нужны bounded contiguous aliases с прежней physical identity и возможностью выбрать хвост, без обрезания основания.
- **CR07 / P1:** answer-review C начинает с окна decisions=[] и только OPEN notification history48. Trace17–19 показывает выдуманный приоритет48, затем question ID какanswer decision ID; corrections истощаются без actual24decision. Strict validation предотвращает false resolution, но цикл не закрывается. [Точные запросы/ответы](final4-C-answer-review-trace.json). Нужен request-specific план с текущим Q/decision и подходящими source windows.

Прежняя classification-проблема закрыта: новые поля required, legacy schema отдельный, unknown selected IDs явно отвергаются. Прежний scroll-дефект закрыт независимо в том же Chromium fixture: stored250/57 → after250/57, native center calls=[], правильная строка/фокус. [Native proof](head1313-scroll-repro.json). Hash-path передан таблице через существующий resultLocation.

Проверки: **21 targeted backend passed**, **15 targeted UI passed**, native Chromium regression passed, `git diff --check` passed. Полный suite и платные вызовы не запускались. Изменений tracked-файлов нет.

Семантика B/C отрицательная и вынесена отдельно: [57 условий и сравнение baseline](semantic-review-final4-BC.json), [кратко](semantic-review-final4-BC.md). A ещё не представлен. Новые исправления bounded bindings/answer-review пока только сообщены implementer’ом и этим выводом не приняты.

[Machine-readable code review](code-review-1313a6b.json).
