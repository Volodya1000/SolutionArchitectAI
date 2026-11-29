# Публикация архитектуры в локальный Git

Сервер выбирает Workspace/Project/Task, repository UUID и task ref из PostgreSQL.
Клиент передаёт operation_id, текущую draft_version, полный expected_head и reason.
JSON модели не выбирает путь, ветку или автора. Git хранится в сохраняемом volume;
backend image содержит Git и работает от UID 10001.

## Первоначальная настройка

Миграции не создают Git и не назначают старым черновикам новую базу. Администратор
настраивает server Workspace и выполняет явный provisioning для его проекта.
Для уже готового repository provisioning проверяет существующий main; потерянный
volume не заменяется пустым репозиторием.

В изолированном окружении с мигрированной PostgreSQL и собственными Git/file roots:

```sh
uv run --locked --project backend python -m tools.architecture_publication_smoke \
  --project 10000000-0000-4000-8000-000000000001 --provision \
  --output .build/pr4b/publication-smoke.json
```

Команда создаёт отдельную задачу, сохраняет две редакции, публикует их, повторяет
первую операцию и читает diff/A-01/A-06/A-07. JSON отчёт содержит HTTP transcript,
refs, Git log, fsck и journal этой задачи. Это явное действие с реальными хранилищами;
обычный startup репозитории и незапрошенные публикации не создаёт.

## Commit и журнал

Layout v1 использует sha1 Git objects и per-ID canonical JSON: UTF-8, два пробела,
sorted keys, LF. Frozen recipe содержит точные model/files/blob/tree/commit bytes,
model digest, planned SHA, parent, operation/scope/payload trailers и время автора.
Writer проверяет эти bytes независимо от текущего Domain encoder.

Миграция 0014 добавляет Operation Journal, FK выбранной draft revision, уникальный
ключ Workspace/operation и partial unique active intent для repository/branch.
PostgreSQL запрещает менять intent, замороженные inputs и завершённый результат.
Запросы журнала используют ту же session, что ArchitectureStore.

1. Короткая SQL TX фиксирует prepared и source reservations.
2. Вне SQL проверяются структура и реальные original bytes/parse/fragment/locator/quote.
3. Следующая TX фиксирует inputs_ready и весь frozen recipe до Git write.
4. Writer создаёт objects и staging ref; SQL фиксирует git_prepared.
5. Одна Git ref transaction выполняет task CAS H→C и retention ref C→C.
6. SQL фиксирует доказательство git_published, затем одной TX — completed, точный
   результат, published_draft_version/head и permanent source pins.
7. Staging удаляется только с ожидаемым C после SQL completion.

Git/FileStorage не вызываются внутри пятисекундной SQL TX. Repo OS lock ограничивает
writers; SQL uniqueness и Git CAS отдельно защищают от повторов и конкурентов.
HTTP cancellation не отменяет принятую команду. Startup и periodic recovery читают
pending journal; после shutdown/crash frozen inputs не пересобираются новым codec
или временем. Повтор completed выполняется до проверки нового draft/head, после
проверки доступа и неизменности payload/actor/scope.

Retention и точные commit/tree/digest доказывают исходную публикацию. Потомок или
внешняя перезапись не сбрасывается на C. Неизвестный HEAD, противоречащие refs,
потерянный volume или доказательство требуют reconciliation; reservations и pending
refs сохраняются. Даже административный provisioning не выполняет такую сверку.

## API и сохранённые редакции

- `POST /api/projects/{project_id}/tasks` — task/journal и ветка от проверенного main.
- `POST /api/tasks/{task_id}/architecture/initialize` — явная инициализация старой задачи.
- `GET /api/tasks/{task_id}/architecture` — binding, observed head, published version,
  draft base и pending operations.
- `POST /api/tasks/{task_id}/architecture/publications` — 200 результата, 202 pending
  operation; при SQL outage — 503 с operation_id для последующего GET/retry.
- `GET /api/tasks/{task_id}/architecture/operations/{operation_id}` — сохранённый outcome.
- `GET /api/tasks/{task_id}/architecture/revisions/{sha}` и `architecture/diff?from=…&to=…`
  — только полные SHA разрешённой истории этой задачи, без checkout.
- `architecture/revisions/{sha}/artifacts/{A-01|A-06|A-07}` — общий Git revision envelope.
- `architecture/revisions/{sha}/sources/{source_id}/{metadata|content|parsed}` и
  `architecture-draft/revisions/{version}/sources/{source_id}/{metadata|content|parsed}`
  — сначала pin в доступной редакции, затем точная версия в том же Workspace.

Run/cycle артефакты остаются исходным immutable draft envelope. Отдельный publications
перечисляет публикации этой редакции; published digest относится к обогащённому
кандидату, selected digest — к выбранному черновику. Source/structure checks не
подтверждают дизайн: архитектурная проверка остаётся not_run.

Новая правка после prepared не удаляется и не помечается опубликованной. Если её
base отстал, `GET architecture-draft/base-review?head=…` показывает полный head→draft
diff, включая удаления. `POST architecture-draft/accept-base` проверяет version,
old_base, new_head и reviewed_diff_digest, повторно инвалидирует основания и создаёт
новую immutable редакцию. Для legacy old_base допускается null. Git не меняется;
повтор команды возвращает ранее созданную редакцию.

## Адресная приёмка

Все перечисленные проверки используют настоящие PostgreSQL, Git и FileStorage;
fake допускается на LLM-границе детерминированного полного BRD fixture.

| Контракт | Проверки в backend/tests/integration |
| --- | --- |
| A/B: task isolation, history, точный diff | test_pr4b_acceptance.py, test_architecture_publication_api.py |
| C: initial snapshot, отдельный факт, единые envelopes | test_pr4b_acceptance.py, test_architecture_artifacts_api.py |
| D: replay C1 после C2, payload conflict | test_architecture_publication.py, test_architecture_publication_api.py |
| E: новая правка после prepared и accept-base | test_architecture_publication.py, test_architecture_artifacts_api.py |
| F: семь hard-kill границ и restart | test_architecture_publication_crashes.py |
| SQL outage после CAS, два recovery, cancellation, ref/volume damage | test_architecture_publication_recovery.py, test_task_branch_recovery.py |
| SQL frozen/history guards, source recheck | test_architecture_journal.py, test_architecture_publication_sources.py |

Fixture возвращает десять coded requirements и ещё одну принятую DATA RequirementView.
Все одиннадцать остаются требованиями. A-06 получает факт отдельным явным действием
с новым Object UUID и typed Requirement UUID/revision/SourcePin ссылками. Категория
записи не служит командой её преобразования в факт.

Полный обязательный gate: `uv run --locked --project backend python -m tools.quality full`.
Проверки не являются approval/merge; графический редактор и полноценные семантические
валидаторы остаются следующими этапами.
