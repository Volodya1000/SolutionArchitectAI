# PR 24: адресные исправления и регрессии

База работы — de33829, существующая ветка codex/pr4b-git-publication.
Первый commit исправлений и Git adapter — a0ae653. Публикация не выполняет merge.

## Требования и источники

| Дефект | Исправление | Регрессии |
| --- | --- | --- |
| DATA/STAKEHOLDER/SYSTEM_BOUNDARY исчезали из requirements и получали Object identity | ImportAnalysis регистрирует каждую принятую RequirementView; категория не создаёт объект. Fact — отдельная явная запись с новым UUID и typed Requirement revision/source links | test_architecture_requirement_identity.py: шесть переходов категорий, исходные UUID/text/evidence, старая immutable A-01 и отдельный факт |
| Импорт молча удалял повторённые Object IDs через dict | Импорт сохраняет candidate без исправления дублей; validator отклоняет его, SQL import/mapping откатываются | test_architecture_analysis_merge.py: duplicate candidate и исправленный retry |
| Общий pin мог повысить исходное unverified evidence до verified | Inline SourceRef сохраняет status/reason; общий каталог выбирает консервативную аннотацию независимо от порядка требований | test_architecture_requirement_identity.py: оба порядка общего evidence |
| Один SourcePin ID допускал другую цитату, fragment или locator | Общая evidence_identity связывает document/version/SHA и точные fragment/locator/quote. Display metadata исключены; parser/parse digest проверяются отдельно | test_architecture_pin_identity.py, test_architecture_source_pins.py: подмены и повторная проверка оригинала |
| PASSED CheckResult мог ссылаться на иной scope/subject/input | immutable_source_pin v2 использует общий input digest и точную singleton связь source_ids/SubjectRef/evaluated_scope | test_architecture_source_checks.py: четыре вида подмены, положительный и display-only случаи |
| Исторический Requirement ref позволял source_fact ссылаться на чужой pin каталога | Registry сверяет source_ids с evidence именно зарегистрированной UUID/revision, включая исторические редакции | test_architecture_analysis_merge.py: неверный и корректный historical pin |
| SQL разрешал UPDATE/DELETE старого draft | Миграция 0013 ставит BEFORE UPDATE OR DELETE trigger; append и accept-base создают новую строку | test_workspace_migration.py: raw/canonical/validation/base UPDATE и DELETE, append/last-valid, перенос с 0010; test_architecture_artifacts_api.py: legacy null base и сохранённая старая редакция |

Неполные documentary aliases сохраняются как metadata. Им не добавляются вымышленные
fragment/quote или подтверждение. SourcePinService повторно проверяет реальные bytes,
parse и evidence при публикации; старый PASSED check не заменяет эту проверку.

## Адресные исправления протокола Tasks 5–8

| Дефект, воспроизведённый при реализации | Исправление и проверка |
| --- | --- |
| CreateTaskBranch replay отвергал собственную операцию после продвижения ref | Атомарный intent marker связывает scope/ref/base/operation; replay возвращает исходную базу без reset. test_architecture_git.py |
| Frozen writer зависел от текущего serializer | Recipe хранит model bytes и raw objects; writer проверяет fixed layout, hashes, tree, parent и trailers без нового encode. Тест меняет формат текущего codec и удаляет недостижимый объект. test_architecture_git.py |
| Recipe можно было перепривязать к другому operation/payload | Проверяются точные frozen trailers вместе с OID/tree/model digest. test_architecture_git.py |
| Создание task и journal могло разойтись после crash | Task и prepared intent фиксируются одной session/TX с выбранным main, actor и command. test_task_branch_recovery.py |
| Legacy Source мог обойти проверку источников публикации | Publication candidate отклоняет metadata-only Source; SourcePin каждый раз проверяет оригинал. Повреждение bytes после PASSED вызывает durable rejection даже после восстановления файла. test_architecture_publication_sources.py |
| Потеря retention и reset ветки могли повторить CAS уже известной публикации | Сохранённая стадия git_published не допускает нового CAS при противоречащем Git evidence; pending/reconciliation удерживает reservations. test_architecture_publication_recovery.py |
| Неизвестный потомок C или внешний ref после initialization скрывался готовой SQL-привязкой | Исходный result сохраняется, observed HEAD учитывается отдельно, неизвестный advance/rewrite помечается reconciliation_required. test_architecture_publication_recovery.py, test_task_branch_recovery.py |
| Явный provisioning мог создать пустую замену потерянному volume | SQL readiness/существующий task HEAD требуют чтения прежнего main; повторное создание запрещено. test_architecture_publication_recovery.py |
| Regex запрета NUL в reason генерировал Zod, нарушающий ESLint | Типизированный field_validator сохраняет отказ backend до side effect; контракт перегенерирован. test_architecture_publication_api.py проверяет 422 |
| Новый create-task проверял readonly до разрешения project scope и менял foreign/unknown 404 на 403 | project_scope сначала разрешает проект в server Workspace, затем проверяет can_write; для чужого/неизвестного остаётся 404, для своего readonly — 403. test_architecture_boundary_regressions.py |
| Linux Pylint пытался импортировать Windows-only msvcrt в platform branch | Узкий import-error suppression на условном stdlib import, симметрично fcntl на Windows; Linux module lint и настоящие OS-lock tests, без изменения блокировок |

Остальные адресные проверки протокола: fresh-session prepared до Git; immutable
frozen journal; replay C1 после C2; payload conflict; v+1 после prepared v; полный
base-review с удалениями и idempotent append; семь hard-kill точек процесса с реальными
PostgreSQL/Git/FileStorage; два recovery workers; HTTP cancellation; реальная
недоступность PostgreSQL после CAS; staging mismatch и потеря volume.

Команды и соответствие A–F приведены в [контракте публикации](architecture-publication.md).
Обязательный итоговый gate — tools.quality full; прежний зелёный CI не заменяет
проверку конечного дерева. AC-06/AC-11/AC-17 остаются partial, approval и merge
не входят в этот срез.
