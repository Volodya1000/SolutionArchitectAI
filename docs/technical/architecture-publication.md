# Публикация архитектуры в локальный Git

Сервер выбирает Workspace/Project/Task, repository UUID и task ref из PostgreSQL.
Клиент передаёт operation_id, номер выбранной редакции, полный expected_head и причину.
Для исторической редакции он также передаёт результат просмотра изменений.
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
7. Staging удаляется только с ожидаемым C после SQL completion и повторной проверки recipe/refs.

Git/FileStorage не вызываются внутри пятисекундной SQL TX. Repo OS lock ограничивает
writers; SQL uniqueness и Git CAS отдельно защищают от повторов и конкурентов.
HTTP cancellation не отменяет принятую команду. Startup и periodic recovery читают
pending journal; после shutdown/crash frozen inputs не пересобираются новым codec
или временем. Повтор completed выполняется до проверки нового draft/head, после
проверки доступа и неизменности payload/actor/scope.

Retention и точные commit/tree/digest доказывают исходную публикацию. Потомок или
внешняя перезапись не сбрасывается на C. Неизвестный HEAD, противоречащие refs,
потерянный volume или доказательство требуют reconciliation. При неоднозначном
исходе reservations и pending refs сохраняются. Если отсутствие публикации доказано
(нет retention и опубликованного потомка, recipe/refs согласованы), конфликт завершается
с сохранённым evidence и освобождением reservations. Неизвестный Git HEAD относительно
SQL переводит только эту задачу в reconciliation_required. Устаревший клиент при
согласованных SQL/Git получает 409, задача остаётся READY. Даже административный provisioning не выполняет такую сверку.

## Обслуживание staging и внешних конфликтов

Завершённый journal и его исходный результат остаются неизменяемыми. Cleanup после
SQL success не меняет успех на ошибку; сбой регистрируется как
`publication_staging_cleanup_pending` с operation UUID. Повтор публикации и адресное
обслуживание завершённой операции повторно проверяют frozen recipe, staging и retention,
затем одной Git ref transaction проверяют наблюдаемые task/retention refs и удаляют
только `refs/operations/<operation UUID>` с ожидаемым SHA и `--no-deref`. Символический
staging отклоняется; ошибка проверки ancestry не считается доказательством отсутствия
публикации. Retention,
опубликованный commit и task ref не удаляются. Противоречивые refs остаются для оператора.

Completed не включаются в обычный pending recovery. После падения между SQL completed
и cleanup оператор может безопасно выполнить в том же настроенном окружении:

```sh
uv run --locked --project backend python -m tools.cleanup_publication_staging \
  --task TASK_UUID --operation OPERATION_UUID
```

Команда не запускает workers или общее recovery. Она принимает только завершённую
операцию доступной задачи, печатает её исходный
результат и повторяет cleanup идемпотентно. Вывод успешного результата сам по себе
не доказывает уборку: при отказе проверяйте warning и наличие staging ref. Противоречие
не исправляется командой. Для поиска оставшихся операций оператор сопоставляет
`refs/operations/*` с `architecture_operations` по Workspace/operation UUID; наличие
одного ref без соответствующего журнала не даёт права удалить его. Новый планировщик
или автоматическое принятие внешних коммитов не добавлены.

При reconciliation_required:

1. Остановить writers затронутой ветки, сохранить копии Git volume, SQL journal,
   draft revisions, reservations и source files. Зафиксировать SQL HEAD, наблюдаемый
   Git HEAD, expected/planned SHA, refs/operations, refs/revisions и commit trailers.
2. Выполнить read-only `git fsck --full` и сравнить commit/tree/model bytes с frozen
   recipe. Проверить происхождение внешнего HEAD. `base-review` допускает только
   начальную базу задачи и её зарегистрированные успешные публикации; неизвестный
   внешний D через accept-base не принимается.
3. При неопределённом исходе сохранить reservations и refs. Не делать reset/force update,
   не редактировать immutable journal или старые черновики. Решение о восстановлении
   повреждённого хранилища либо отдельном переносе проверенных внешних изменений
   принимает оператор после разбора; автоматического способа снять reconciliation
   в этом срезе нет. До этого задача остаётся заблокированной, соседние работают.
4. При доказанном отсутствии публикации использовать сохранённый конфликт/evidence;
   reservations уже освобождены. После устранения причины оператором адресная команда
   выше может убрать оставшийся согласованный staging завершённой операции.

HTTP API и схема БД не изменены; гарантии immutable completed journal сохранены.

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

## Публикация предыдущего черновика

В разделе задачи «Публикация» архитектор может выбрать Ч1, когда рабочая
редакция уже Ч2. Для просмотра служит
`GET /api/tasks/{task_id}/architecture/publication-review?draft_version=1&head=…`.
Сервер возвращает изменения от HEAD ветки до выбранного снимка, версии и
контрольные суммы черновиков. Чтение сохраняет состояние задачи и ветки.

При подтверждении клиент отправляет прежнюю команду публикации с полем
`selection`. В нём закреплены текущий номер черновика на момент просмотра,
контрольная сумма выбранной редакции и контрольная сумма просмотренных изменений.
Сервер повторно сверяет выбор, базу и применимость модели, проверяет её структуру
и исходные файлы. Если во время просмотра изменился HEAD или появился новый
черновик, архитектор открывает актуальное сравнение. Команды без `selection`
сохраняют прежнее поведение для текущего черновика и совместимость с журналом.

После публикации Ч1 ветка указывает на её снимок H0a. Система сохраняет
Ч2 с исходной базой. Для продолжения архитектор открывает сравнение H0a → Ч2
и подтверждает новую базу. Это создаёт новую рабочую редакцию с исправлением.
Для записи исправления в Git нужна отдельная публикация. Оба коммита
и первоначальные черновики доступны из истории задачи.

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
| Final A–E: stale client, external HEAD, cleanup, ambiguous reservations | test_publication_final_acceptance.py |

Git-only регрессии в `backend/tests/infrastructure/test_architecture_git.py` проверяют
атомарность cleanup при внешнем изменении retention, символический staging и повреждённую
историю ancestry на настоящем Git.

Fixture возвращает десять coded requirements и ещё одну принятую DATA RequirementView.
Все одиннадцать остаются требованиями. A-06 получает факт отдельным явным действием
с новым Object UUID и typed Requirement UUID/revision/SourcePin ссылками. Категория
записи не служит командой её преобразования в факт.

Полный обязательный gate: `uv run --locked --project backend python -m tools.quality full`.
Эти проверки подтверждают контракт публикации. Следующие этапы добавят просмотр
проекций в чате, предложения с review черновика и независимые архитектурные
проверки. Согласование и merge точной редакции описаны в [Git workflow](git-workflow.md).
