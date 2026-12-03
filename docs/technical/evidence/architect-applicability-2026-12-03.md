# Явное подтверждение применимости архитектором

Исполняемый код: `a94be248c7bb1f4c2ac3074d02ed6c21d6738073`.
[Полный код проверенной интеграции](architect-applicability-2026-12-03/integrated-code.zip),
[manifest с SHA-256](architect-applicability-2026-12-03/verification.json),
[логи проверок](architect-applicability-2026-12-03/checks.zip).
Это продолжение PR #34; merge PR и смена его base не выполнялись.

## Поведение и граница доверия

Первоначальный false-ready возникал в `preview`: структурно допустимый кандидат
создавался без проверки полного обязательного обоснования. Acceptance повторял
тот же preview. Прежний guard закрыл DR-06, но блокировал также посторонние
unscoped constraints. Теперь карточка предлагает явное решение архитектора:
применимо / не применимо / не определено, с причиной для определённой области.
Сервер сам выбирает полный неоднозначный каталог; клиент не задаёт его охват.

Серверный record связывает точный response, требование, компонент/назначение,
задачу, request/view, роли, provenance, редакции и весь каталог модели. Решение
сохраняется с actor/time и snapshot/review digest под Git/SQL блокировками.
Новый материал, несовпадающая редакция, неполный список или устаревшая форма
не могут молча сохранить прежнее разрешение. Недоступный источник блокирует
выдачу всего review, включая replay, без частичного раскрытия каталога.
Используется существующее право локального архитектора `can_write`, без новой RBAC.

Применимое условие требует полной цитаты текущего основания в исходном rationale,
проверенного источника и отдельного подтверждения достаточности человеком.
Цитата доказывает связь с источником, а не SLA. Неприменимое условие также нельзя
исключить без проверенного источника. Неразрешённые строки блокируют ready.
Формально известное обязательное правило отсутствует в списке отменяемых строк;
попытка передать его как исключение отклоняется. Straight-through control с
формальной применимостью продолжает работать без этого дополнительного шага.

Readiness повторяется перед candidate, при чтении старой ready-карточки и дважды
при acceptance. Исходный response не переписывается; цитаты не дописываются.
CheckResult служит аудитом, а доверие исходит из сохранённого серверного review.
Публикация проверяет принятую серверную запись и точное совпадение кандидата;
импортированный CheckResult не даёт такого права. Acceptance и Git-публикация
остаются разными явными командами.

## Архив и контрольные случаи

[Исходный red→green DR-06](design-readiness-2026-12-03.md) и архивы сохранены.
SHA-256 `final-full.zip`:
`0278e0c861cd6cd5a6b4e37c4aece00b7ef07a78894c3943b8da0659f95fd5f0`.
[25 повторов без подтверждения](architect-applicability-2026-12-03/replay-without-confirmation.json)
снова дают needs_input; DR-02/07/09 сохранены. Новых model requests в replay — 0.

Во всех следующих архивных ContextPack нет typed roles/formalization для
определения области. В пробе все неоднозначные условия явно обозначены
применимыми на входе review. Это синтетический scope fixture, а не экспертная
сертификация архивных решений и не новая оценка Gemini.

| Case ×3 | Требование | Компонент | После явной применимости |
| --- | --- | --- | --- |
| DR-01 | R-01 rev 2 | Кедр-14 | needs_input: нет полного rationale support R-06 |
| DR-04 | R-01 rev 2 | Клён-64 | needs_input: нет полного rationale support R-06 |
| DR-06 | R-01 rev 7 | Ольха-56 | needs_input: нет rationale support R-06 и ARCH-02 |

[Точные ответы, choices и diagnostics](architect-applicability-2026-12-03/replay-with-applicable-confirmation.json).
Все три DR-06 также проверены через обычный accept HTTP endpoint до и после
сохранённого scope fixture: ни одной новой редакции или Git commit. Для этих
исторических UUID source/preflight boundary явно контролируется тестом;
реальные bytes/parse/permissions проверены отдельными HTTP controls.
DR-01/04 не объявляются доказанными correct false negatives.

Реалистичный control содержит применимое формальное правило разделения ролей
и посторонний payroll constraint с настоящим загруженным источником. До решения
об области — needs_input. После явного исключения payroll — ready; параллельные
одинаковые accept-команды создают одну редакцию, Git меняется отдельной публикацией.
Другой HTTP control с применимым условием отложенной доставки и полной цитатой
остаётся needs_input без semantic acknowledgment, затем становится ready и
принимается. Его поддержанный response задан контролируемым fake generator;
это не свидетельство способности настоящей модели выполнять SLA.

## Выполненные проверки

- Backend-static прошёл, включая strict Mypy, Pylint, Bandit, import/complexity gates.
  После уточнения теста выбранного target дополнительно проверены его 20 unit cases.
- Backend-unit: 1082 passed, 1 Windows skip. Readiness/applicability subset: 46 passed.
- Реальные HTTP/PostgreSQL/Git: 65 passed; затем 7 focused passed
  (6 повторных и новый applicable/semantic control). Проверены auth, cross-task,
  stale form/catalogue race, неполное покрытие, редакции, запрет formal override,
  source denial/replay, неподтверждённый импорт и DB immutability.
- Frontend: 192 passed с coverage; дополнительно 21 focused passed после явных
  сообщений об устаревшем/недоверенном review при публикации. Lint, typecheck,
  format, API contract check, production build и repository-static прошли.
- Настоящий браузер с real HTTP/PostgreSQL/Git и fake LLM прошёл
  confirm → ready → accept → separate publish на исполняемом SHA выше.
  [Trace и harness](architect-applicability-2026-12-03/browser-trace.zip),
  [ответы и промежуточные HEAD](architect-applicability-2026-12-03/workflow.json),
  [до решения](architect-applicability-2026-12-03/scope-unresolved.png),
  [сохранённая область](architect-applicability-2026-12-03/scope-confirmed-ready.png),
  [до публикации](architect-applicability-2026-12-03/accepted-before-publication.png),
  [после публикации](architect-applicability-2026-12-03/published-separately.png).

## Интеграция и оставшиеся границы

`main` `1d4324ba985ef5635cf33f0d1018357bbc6b6c80` действительно влит в feature
коммитом `6b7c3fe8746ee73e018c8f43895e0c0ad79a03b8`; #33 и #35 — предки.
Никакого rebase/force не было. Разрешены только CHANGELOG (обе стороны) и
Dockerfile fake LLM (точная версия main с chmod). Повторный isolated merge-tree
с этим main даёт тот же code tree `d04a971c5ae1be2f1e133480016b487c56fa7696`.

Живой PR всё ещё имеет base `codex/architecture-design-6a`
`37094473c11a7ccaf36c320fdd8fc22de9850224`. Для доставки в main родителю нужно
согласовать base → `main` и провести независимый review.
[Точный intended-target diff](https://github.com/Volodya1000/SolutionArchitectAI/compare/1d4324ba985ef5635cf33f0d1018357bbc6b6c80...a94be248c7bb1f4c2ac3074d02ed6c21d6738073).
Итоговый delivery SHA и его текущий CI указаны в [PR #34](https://github.com/Volodya1000/SolutionArchitectAI/pull/34);
старый success не считается CI нового SHA.

Редактирование принятого кандидата намеренно делает scope certificate устаревшим.
Экран пересмотра уже принятого решения относится к PR7 и здесь не реализован;
изменённое решение этим узким путём опубликовать нельзя. Экспертное определение
области и достаточности остаётся человеческим суждением. Live/paid inference,
новая Gemini series, изменение DesignResponse/модели/transport и публичный релиз
не выполнялись. Независимая приёмка принадлежит родителю.
