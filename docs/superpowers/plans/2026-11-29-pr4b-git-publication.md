# PR 4B Git Publication Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Человек публикует выбранный черновик в ветку задачи и воспроизводимо читает историю/A-01/A-06/A-07 после повторов, конкуренции и перезапуска.

**Architecture:** PostgreSQL хранит авторитетную область Workspace/Project/Task, immutable drafts и Operation Journal. Локальный bare Git хранит per-ID модель; заранее замороженные commit bytes/SHA, staging ref и CAS позволяют восстановить внешний эффект без второго коммита. Domain расширяется недостающими предметными сущностями и единой инвалидацией; источники проверяются существующим документным контуром.

**Tech Stack:** Python 3.13, FastAPI, Dishka, SQLAlchemy/Alembic, PostgreSQL 17, Git CLI в Linux backend container, uv; pnpm 12.21.0 для существующих generated frontend contracts.

**Spec:** [2026-11-29-pr4b-git-publication-design.md](../specs/2026-11-29-pr4b-git-publication-design.md).

Статус: **план для утверждения, не разрешение исполнения**. База `main` = `b58c052fc01fc0602f5b3fde20e01eb29f979271` после PR #22. Все Create/Modify/Test ниже — будущие изменения. При подготовке этого плана код, миграции и Git-репозиторий не создаются.

## Global Constraints

- Один PR, законченный вертикальный срез; partial AC-06/AC-11/AC-17 не объявляются полным MVP.
- PostgreSQL Workspace/Project/Task — источник области; модель JSON не даёт полномочий.
- Один локальный backend writer, PostgreSQL 17 и сохраняемые Git/file volumes.
- Runtime `format_id=saa-runtime`, `schema_version=1.1`; отдельный от документарного `record_type` формата. Git layout `layout_version=1`, object format `sha1`.
- Python Domain остаётся источником предметной логики; классы не генерировать из JSON Schema.
- UTF-8, два пробела, sorted keys, LF + завершающий LF; ID-наборы сортировать, tree order и точки линий сохранять.
- Существующие UUID/revision, provenance, author/reason, source pins и история сохраняются.
- Полная зависимостная инвалидация команд и импорта до Git-публикации.
- SQL journal, frozen commit bytes/OID до Git write, staging, CAS + retention transaction, доказательное recovery.
- Строгая проверка current draft version при prepared; новые правки после неё сохраняются отдельно.
- Публикация — явная команда человека; commit не Approval; GitLab/GitHub PR/MR, merge, финальное approval, графический/визуальный UI и новые Qwen эксперименты исключены.
- Использовать StoreContext, Dishka, DocumentService/FileStorage и текущие gates; Git не вызывается внутри 5-секундной SQL-транзакции.
- A–F испытывать на настоящих Git/PostgreSQL/FileStorage; fake только на LLM-границе. Тесты — штатный create_app(), независимые SQL sessions, без исправления DI внутри теста.
- Полные типы backend, *_protocols.py для портов, без нового общего UoW/framework; root CHANGELOG при реализации.

## Review Focus

1. Подмена scope/пути/ветки/actor и знание чужого SHA: не должны дать доступ к чужому Workspace; Task JSON не выбирает repo. Тесты задач 2, 4, 7.
2. Legacy 1.0 и вручную импортированные confirmed/approved: не должны породить фиктивное качество или незаметно потерять требования/metadata. Тесты задач 1, 3, 4.
3. Частичный/изменившийся анализ и новый BRD: первоначальные артефакты не должны собираться из latest записей. Тесты задач 4, 7.
4. HTTP cancellation, SQL outage после CAS и внешняя ref rewrite: неизвестный исход не должен превращаться в rollback/новый commit. Тесты задач 6, 8.
5. Новая правка после prepared, конкурентный retry и источник другой задачи того же Workspace: правка не теряется, pin доступен только через серверную область, результат старого operation неизменен. Тесты задач 2, 4, 6, 8.

---

## 1. Карта файлов и проверок

Существующая основа: `backend/src/solution_architect_ai/` (далее **B**). Полные пути строятся добавлением B к указанным ниже подпутям. Все новые DTO/протоколы типизированы; имена здесь — согласуемый план, не существующие символы.

| Область | Создать | Изменить |
| --- | --- | --- |
| Domain | `B/domain/architecture/{requirements,checks,analysis,invalidation}.py` | `B/domain/architecture/{model,commands,operations,validation}.py`, exports |
| Scope/tasks | `B/application/protocols/task_protocols.py`, `B/application/models/task_models.py`, `B/application/services/task_service.py`, `B/persistence/tasks/store.py`, `B/presentation/task_routes.py` | `B/persistence/models.py`, `B/config/models.py`, `B/di/architecture.py` |
| Persistence | `B/persistence/architecture/{operation_models,operation_store,migrations_v1}.py` | `B/persistence/architecture/{models,store,codec,canonical}.py`, `B/application/protocols/architecture_protocols.py` |
| SQL schema | `B/persistence/migrations/versions/0011_workspace_scope.py`, `0012_architecture_publication.py` в той же директории | `B/persistence/schema.py` только если требуется текущим механизмом регистрации |
| Sources/analysis | `B/application/services/{source_pin_service,architecture_analysis_service}.py` | `B/application/protocols/document_protocols.py`, `B/persistence/documents/document_store.py`, `B/application/protocols/architecture_protocols.py` |
| Git | `B/infrastructure/git/{repository,git_objects,git_commands,repository_lock,model_files}.py` | `backend/Dockerfile`, настройки только по необходимости |
| Publication | `B/application/models/publication_models.py`, `B/application/services/architecture_publication_service.py`, `B/application/workflows/architecture_recovery.py` | `B/application/services/architecture_service.py`, ошибки архитектуры |
| API/DI | `B/presentation/architecture_publication_routes.py` | `B/presentation/{api,architecture_routes}.py`, `B/di/{architecture,main}.py`, `frontend/openapi.json`, `frontend/src/shared/api/generated/` |
| Приёмка | `backend/tests/fixtures/pr4b/`, `backend/test_helpers/{architecture_resources,publication_process}.py`, integration/unit tests ниже, `tools/architecture_publication_smoke.py` | isolated runtime/gates, документация, CHANGELOG |

`tasks/store.py` обслуживает только отсутствующий сейчас task/scope lifecycle и использует существующий SQL Base/StoreContext. OperationStore — реализация запросов для ArchitectureStore на **той же сессии**, не независимый repository/UoW. Domain SQL DTO не импортирует. Не переносить всю extraction/clarification логику и не создавать общий orchestration framework ради двух use cases.

## 2. Порядок исполнения после утверждения

### Task 1: Полный перенос предметных данных и миграция runtime

**Files:** Domain и codec из карты; `backend/tests/unit/test_architecture_model_v11.py`, `test_architecture_migrations.py`, `backend/tests/fixtures/pr4b/reference-mapping.json`.

**Interfaces:**

- Consumes: существующие ArchitectureModel, RequirementCategory, SourceLocator; документарный комплект 1.1.
- Produces: `Requirement(id: UUID, revision: int, code: str | None, category: RequirementCategory, original_text: str, normalized_text: str, status: str, evidence: tuple[SourcePin, ...], coverage: RequirementCoverage)`; `ArchitectureRule`, `DecisionStatus`, `CheckResult`, `CheckReport`, `TaskArchitectureScope`, `AnalysisSnapshot` по таблице spec §4.
- `SourcePin` сохраняет source UUID, реальные document/version UUID, sha256, metadata, fragment/locator/quote, parser_version/parse_digest. Внешние symbolic IDs — отдельные display поля.
- `ArchitectureCodec.decode(raw: str) -> DecodedModel`, `.encode(model: ArchitectureModel) -> str` сохраняют существующий interface; decode читает 1.0 и saa-runtime 1.1. `migrate_v1_document(document: LegacyModelDocument) -> ArchitectureModel` — чистая функция адаптера.

- [ ] Написать failing tests: полный explicit mapping эталона сохраняет 31 object, 26 relationship, 10 requirement, 11 rule, 6 decision, 10 documentary check, 5 исходных source alias, 2 view; metadata/platform/renderer не теряются. UUID реальных документов в fixture определены отдельно от aliases.
- [ ] Написать failing tests round-trip: Decision.status независим от approval; Quality.check_ids разрешаются; pending/stale валидны; requested 1.0 maps pending; historical approved без inputs maps stale; 1.0 raw bytes и историческая диагностика не переписываются.
- [ ] Запустить `uv run --locked --project backend python -m pytest -c backend/pyproject.toml backend/tests/unit/test_architecture_model_v11.py backend/tests/unit/test_architecture_migrations.py -q`; зафиксировать конкретные FAIL на отсутствующих полях/миграции.
- [ ] Добавить dataclasses/enums, явные mapping и canonical sorting. R/N/SEC codes не превращать в runtime UUID, не парсить basis prose как единственную ссылку. Существующие requirement UUID не переназначать. Legacy без данных не получает вымышленные evidence/check success.
- [ ] Повторить targeted tests и существующие `backend/tests/unit/test_architecture.py`, `test_architecture_contracts.py`; ожидается PASS с сохранённым контрактом invalid draft/last_valid и неизвестных версий.
- [ ] Будущий commit: `feat: preserve complete architecture model and migrate runtime drafts`.

### Task 2: Workspace scope и task lifecycle без доверия JSON

**Files:** Scope/tasks и `0011_workspace_scope.py` из карты; `B/application/models/clarification_models.py` только если нужен совместимый factory existing ActorContext; `backend/tests/integration/test_architecture_scope.py`, `test_workspace_migration.py`.

**Interfaces:**

- Produces: `TaskBinding(task_id, project_id, workspace_id, repository_id, branch_ref, base_main_sha, head_sha, git_state)` с typed UUID/SHA/status.
- `TaskStore.resolve_task(task_id: UUID, actor_id: UUID, allowed_workspace_id: UUID) -> TaskBinding`, `resolve_project(project_id: UUID, allowed_workspace_id: UUID) -> ProjectScope`, `prepare_task(command: CreateTask, scope: ProjectScope) -> TaskIntent`; в первой задаче lifecycle сохраняет initializing, Git completion в Task 6.
- `TaskService.authorize(task_id: UUID, *, write: bool = False) -> TaskBinding`; фабрика task-bound ActorContext/StoreContext возвращает новую область, APP singleton не мутируется.

- [ ] Написать PostgreSQL tests backfill проекта, FK Workspace, запрета reparent готовой task; migration не создаёт Git и не меняет raw drafts. Неоднозначная конфигурация получает явную ошибку, не случайный Workspace из fixture.
- [ ] Написать HTTP tests через create_app(): две task одного server Workspace доступны architecture API; чужой Workspace/неизвестная task 404, can_write=false 403. Ввод workspace/repository/ref/author через wrapper отвергается; mismatched model.workspace_id сохраняется invalid и не меняет last_valid.
- [ ] Targeted запуск: `uv run --locked --project backend python -m pytest -c backend/pyproject.toml backend/tests/integration/test_architecture_scope.py backend/tests/integration/test_workspace_migration.py -q` в существующем isolated PostgreSQL runtime; проверить FAIL до изменения scope.
- [ ] Реализовать Workspace/FK/repository binding и server config; узкую task-bound фабрику Dishka. Существующие default chat/extraction endpoints не переключать на клиентскую произвольную task. Схема SHA/ref для старых task nullable только пока uninitialized.
- [ ] Повторить targeted tests; добавить регрессию на параллельные запросы двух task, чтобы APP actor не перетекал между ними; ожидается PASS.
- [ ] Будущий commit: `feat: resolve architecture scope through workspace project and task`.

### Task 3: Исправить инвалидацию общих и зависимых результатов

**Files:** `B/domain/architecture/invalidation.py`, операции/валидация/команды и ArchitectureService; `backend/tests/unit/test_architecture_invalidation.py`, `backend/tests/integration/test_architecture_import_invalidation.py`.

**Interfaces:**

- `invalidate_changes(previous: ArchitectureModel, candidate: ArchitectureModel) -> ArchitectureModel` — одно место вычисления old/new changes и dependency closure.
- `dependent_subjects(model: ArchitectureModel, changed: tuple[SubjectRef, ...]) -> tuple[SubjectRef, ...]`; `SubjectRef(kind, id, revision)` используется checks/provenance/decisions.
- Consumes typed entities Task 1; commands/import-analysis/import model применяют тот же алгоритм.

- [ ] До исправления продемонстрировать FAIL: rename общего компонента оставляет confirmed у зависящего check; смена интерфейса → interaction → data_flow не снимает актуальность; owner/storage/platform цепочка глубины >1 пропускается. Проверять итоговое публичное поведение, не вызов helper.
- [ ] Добавить tests import обхода (`confirmed/approved` поверх изменённых inputs), циклических зависимостей, независимого объекта/check; accepted Decision сохраняет status при stale основаниях. Локальный move меняет только renderer-dependent результат.
- [ ] Выполнить targeted `uv run --locked --project backend python -m pytest -c backend/pyproject.toml backend/tests/unit/test_architecture_invalidation.py backend/tests/integration/test_architecture_import_invalidation.py -q`; сохранить подтверждение faulty behavior.
- [ ] Реализовать fixed-point reverse dependencies; historical check result/details сохранить с stale, quality→needs_review, approval pending/approved→stale. Не сбрасывать независимые решения/координаты. Подготовка публикации повторно проверяет digest inputs.
- [ ] Повторить targeted tests и `test_architecture.py`/`test_architecture_api.py`; ожидается PASS. Этот шаг обязательная зависимость любой публикации.
- [ ] Будущий commit: `fix: invalidate all affected architecture results before publication`.

### Task 4: Реальные source pins и immutable snapshot принятого анализа

**Files:** Sources/analysis из карты, `B/persistence/architecture/{models,store}.py`, часть `0012_architecture_publication.py`; `backend/tests/integration/test_architecture_source_pins.py`, `test_architecture_analysis_snapshot.py`; fixtures `pr4b/{accepted-requirements,initial-facts,expected-artifacts}.json`.

**Interfaces:**

- `SourcePinService.verify_source_pins(scope: RepositoryScope, pins: tuple[SourcePin, ...]) -> tuple[SourceVerification, ...]` использует DocumentService/FileStorage, с task-aware контекстом по серверному владельцу версии.
- `DocumentStore.get_version_in_workspace(version_id: UUID, workspace_id: UUID) -> DocumentVersionView`; `.get_parse_in_workspace(version_id: UUID, workspace_id: UUID) -> StoredParse | None` — узкий разрешённый read, существующие task routes не ослабляются.
- `ArchitectureAnalysisService.import_analysis(task_id: UUID, command: ImportAnalysis) -> DraftView`; `ImportAnalysis(operation_id, expected_version, run_id, expected_cycle, expected_resume_version)`.
- `ArchitectureStore.append_analysis_snapshot(...) -> DraftRevision`: на той же session читает выбранные records extraction/clarification, фиксирует снимок и mapping; конкретный typed `AnalysisSnapshotInput` включает версии из spec §4.1, не непроверенные dict.
- `ArchitectureStore.register_requirement_revision(workspace_id: UUID, requirement: RequirementInput) -> Requirement` и аналог rule: immutable registry/mapping по spec §4; UUID существующего RequirementView сохраняется, revision впервые назначает сервер. Same latest content/evidence digest→no-op, изменение→max+1 под lock, исторический replay сохраняет прежний mapping. Таблицы registry входят в `0012_architecture_publication.py`.
- `ArchitectureStore.reserve_sources(operation_id: UUID, version_ids: tuple[UUID, ...]) -> None` / `finalize_source_pins(operation_id: UUID, commit_sha: str) -> None` используются Task 6.

- [ ] Failing source tests: корректная пара file/version/bytes/fragment/locator проходит; валидный по форме ложный SHA, чужой document, quote из другого fragment, wrong range, повреждённый оригинал/parse и неизвестная symbolic version не проходят. Источник соседней task того же Workspace доступен; другого Workspace — 404.
- [ ] Failing snapshot tests: полный reporting-system.md (18047 bytes, SHA из spec), детерминированные 10 принятых requirements и явно размеченные факты через штатный pipeline; initial A-01/A-06/A-07 по run/cycle имеют одну immutable draft binding. Partial analysis/stale cycle конфликтуют; no questions/no assumptions для первого fixture.
- [ ] Запустить два integration модуля в isolated runtime, подтвердить FAIL. Затем реализовать проверку оригинальных bytes/parse/locator, reservation/retention query, snapshot mapping существующих IDs. Не использовать путь из Source JSON для чтения файла, не генерировать новые требования/архитектуру LLM.
- [ ] Проверить replay import-analysis: тот же operation/payload→та же версия; другой payload→409; snapshot и draft atomic при SQL failure. Requirement без revision получает 1; изменение normalized_text или только evidence даёт 2; no-op сохраняет 2, возврат к исходному содержимому даёт 3. Исторический replay возвращает 1. Поздние clarification changes не меняют initial artifacts; отдельный fixture переносит assumption/risk UUID/revision/actor/time и их связь A-01/A-07.
- [ ] Повторить tests; при смене BRD v2 original pin/parse доступны, удаление зарезервированной/pinned v1 отклоняется. Documentary manual check не выдаётся за runtime check.
- [ ] Будущий commit: `feat: pin immutable sources and snapshot accepted analysis artifacts`.

### Task 5: Bare Git adapter, layout, commit planning и CAS

**Files:** Git из карты, `B/application/protocols/architecture_protocols.py`, `backend/Dockerfile`; `backend/tests/integration/test_architecture_git.py`, `backend/tests/unit/test_git_object_encoding.py`.

**Interfaces:**

- Produces ArchitectureRepository и DTO из spec §6.1: read_head/read_revision/create_task_branch/plan_commit/commit_changes/publish_ref/diff/inspect_operation.
- `plan_commit(scope: RepositoryScope, model: ArchitectureModel, metadata: CommitMetadata) -> FrozenCommit` не меняет Git. CommitMetadata содержит op/scope/draft/parent, payload digest, actor/committer, reason, frozen timestamp/zone и serializer version.
- `commit_changes(scope: RepositoryScope, frozen: FrozenCommit) -> str` пишет exact objects и staging, **не** task ref. `publish_ref(scope, branch_ref, expected_head, result_sha) -> PublishRefResult` атомарно CAS + retention.
- `LocalRepositoryLock.acquire(repository_id: UUID) -> AsyncContextManager[None]`: OS lock с bounded wait; только серверные пути.

- [ ] Написать real Git tests: одинаковые inputs → одинаковые canonical files/tree/commit SHA; plan_commit не создаёт объекты/refs; write дважды → тот же C; delete недостижимого объекта/повтор записи recipe → тот же C. Pure hash encoding независимо сверить с Git CLI для blob/tree/commit.
- [ ] Написать tests atomic verify main + create task, stale main без частично созданной task ref, чужая существующая ветка не присваивается; CAS loser не меняет ref, retention ref появляется в той же transaction. Main/T2 неизменны.
- [ ] Запустить `uv run --locked --project backend python -m pytest -c backend/pyproject.toml backend/tests/unit/test_git_object_encoding.py backend/tests/integration/test_architecture_git.py -q`; до adapter ожидать FAIL.
- [ ] Реализовать plumbing argv без shell, manifest allowlist, regular files only, full SHA validation; repo path только repository binding, никакого checkout. Lock thread/subprocess не блокирует event loop. Добавить Git CLI в image и проверить работу под production UID, используя существующие volumes.
- [ ] Проверить file/entity diff, чтение прежних SHA после следующей записи/удаления task ref с retention; symlink/submodule/path traversal/revspec отвергаются. Повторить targeted tests и `git fsck --full` для test repo, ожидается PASS.
- [ ] Будущий commit: `feat: store immutable architecture revisions in local bare git`.

### Task 6: Operation Journal, publication и recovery

**Files:** Journal/publication/recovery из карты; `B/persistence/tasks/store.py`, DI worker lifecycle; `backend/tests/integration/test_architecture_journal.py`, `test_architecture_publication.py`, `test_task_branch_recovery.py`.

**Interfaces:**

- `ArchitecturePublicationService.publish(task_id: UUID, command: PublishDraft) -> PublicationResult | OperationView`.
- `PublishDraft(operation_id: UUID, draft_version: int, expected_head: str, reason: str)`; `PublicationResult(operation_id, task_id, draft_version, commit_sha, tree_sha, model_digest)`, где model_digest — published_model_digest. Journal дополнительно хранит candidate_id=operation_id и selected_draft_digest; freeze не переписывает draft.
- Расширенный ArchitectureStore: `find_operation(scope, operation_id)`, `prepare_publication(intent: PublicationIntent)`, `freeze_operation(operation_id, frozen: FrozenCommit)`, `advance_operation(operation_id, expected_stage, evidence)`, `complete_publication(operation_id, result)`; все typed DTO из publication_models.
- `ArchitectureRecovery.recover_pending(repository_id: UUID | None = None) -> tuple[OperationView, ...]`, `recover_operation(scope: RepositoryScope, operation_id: UUID) -> OperationView`.
- `TaskService.create(project_id: UUID, command: CreateTask) -> TaskBinding`, `.initialize(task_id: UUID, operation_id: UUID) -> TaskBinding`: тот же журнал command_kind=create_task_branch, без обязательного commit recipe.

- [ ] Написать SQL tests UNIQUE key `(workspace_id, operation_id)`, digest conflict, partial unique active branch intent, row locks, короткие TX; fresh session видит prepared до Git. Replay completed выполняется до current draft/head проверки, но после authorize.
- [ ] Написать publication tests stage transitions из spec §7: prepared/reservation → verify/freeze → git_prepared/staging → CAS/retention → git_published → completed/pins/result → staging cleanup. Structural failure/Git unavailable оставляют draft; semantic not_run допускает публикацию.
- [ ] Написать race тест: новая v+1 после prepared v не удаляется; published_version=v, current=v+1; новая публикация требует явной сверки base. Две вкладки не продвигают ref дважды. После C2 replay O1 возвращает C1. Обогащение source checks меняет только frozen candidate: selected_draft_digest проверяется по v, published_model_digest по commit; исходные bytes v прежние.
- [ ] Запустить три integration модуля в isolated runtime, подтвердить FAIL; реализовать use case с отдельными StoreContext.open() для TX, без Git/FS в открытой SQL-транзакции. inputs_ready=false исключает Git write; frozen bytes и C записаны до него. Не использовать новую дату/serializer при retry.
- [ ] Реализовать startup/periodic recovery, operation GET и защиту от HTTP cancellation, task branch initialization и административный provisioning (в `tools/architecture_publication_smoke.py` либо узкой CLI-команде существующего приложения). Startup не создаёт repo из импортированного JSON и не публикует не запрошенные drafts.
- [ ] Проверить внешние D-потомок C/rewrite, SQL outage после CAS, staging mismatch: доказательство успеха или reconciliation_required; никогда force reset. Блокировка новой записи сохраняется до доказанного terminal outcome; cleanup не удаляет pending pins/refs.
- [ ] Повторить integration tests, source retention и scope regressions; ожидается PASS. Будущий commit: `feat: journal and recover architecture publication across sql and git`.

### Task 7: Публичные routes, история/diff и единые артефакты

**Files:** API/DI из карты; `B/application/models/{task_models,publication_models,architecture_dto}.py`; `backend/tests/integration/test_architecture_publication_api.py`, `test_architecture_artifacts_api.py`; generated TS contracts.

**Interfaces:** Все маршруты, payload/result и status codes из spec §9. `ArchitectureService.read_revision(task_id: UUID, sha: str) -> RevisionView`, `.diff(task_id: UUID, from_sha: str, to_sha: str) -> DiffView`, `.artifact(task_id: UUID, revision: RevisionSelector, artifact: ArtifactKind) -> ArtifactView`; `ArchitectureAnalysisService.artifact(task_id, run_id, cycle, artifact)` читает initial binding, а не latest SQL.

`ArchitectureService.read_source(task_id: UUID, revision: RevisionSelector, source_id: UUID, part: SourcePart) -> SourceResponse` и вариант immutable draft revision: сначала pin принадлежит доступной модели, затем workspace-authorized metadata/original/parse. SourcePart=metadata/content/parsed. Нельзя читать произвольную document version по знанию UUID.

`ArchitectureService.review_draft_base(task_id: UUID, head: str) -> DraftBaseReview`; `.accept_draft_base(task_id: UUID, command: AcceptDraftBase) -> DraftView`. DTO `AcceptDraftBase(operation_id: UUID, expected_version: int, old_base: str, new_head: str, reviewed_diff_digest: str)`; digest и SQL-only алгоритм — spec §7.1. Это явное принятие полного snapshot с diff, без Git merge/rebase.

- [ ] Написать failing tests через штатный create_app() и production route registration: Task create/initialize/get; publication/status/replay/conflict; old/new revision; diff; A-01/A-06/A-07 по SHA и run/cycle. Строго проверить общий revision envelope и точный набор IDs/records.
- [ ] Добавить 404 чужого Workspace/SHA/operation, 403 readonly, 409 head/draft/base/payload/busy/reconciliation, 422 invalid wrapper/model/source и 503 storage. После SQL completed до HTTP response GET возвращает оригинальный result. Нельзя передать actor/path/ref поля. T2 читает pin T1 через source routes, отсутствующий в модели source/чужой Workspace получает 404. Run/cycle envelope остаётся draft с отдельными publications; SHA-envelope всегда содержит digest именно выбранного commit.
- [ ] Написать test base-review→accept-base: raced v+1 на старом H после публикации C становится v+2 на C; прежняя v+1 читается, Git refs неизменны. No-op/replay сохраняет прежний result; новый head/draft/поддельный review digest дают 409. Полный diff показывает удаляемые новым snapshot элементы C.
- [ ] Targeted запуск двух новых API модулей, подтвердить FAIL. Реализовать thin routes и task-bound Dishka factories, exception mapping; Git/domain logic в маршруты не переносить.
- [ ] Генерировать контракты штатно: `pnpm --dir frontend api:generate`; проверить `pnpm --dir frontend api:check`. UI публикации/диффа не добавлять. Повторить новые API tests и существующий `test_architecture_api.py`, ожидается PASS.
- [ ] Будущий commit: `feat: expose architecture publication history and revision artifacts api`.

### Task 8: Реальные A–F, failpoints, документация и окончательная проверка

**Files:** `backend/tests/integration/test_pr4b_acceptance.py`, `test_architecture_publication_crashes.py`, process helper/fixtures/smoke из карты; `tools/quality_runtime.py`/`tools/quality.py` при необходимости включения smoke; [черновики](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/architecture-drafts.md), [Persistence](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/persistence.md), [Git workflow](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/git-workflow.md), [Domain](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/domain-model.md), [Roadmap](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/pull-request-roadmap.md), root CHANGELOG.

**Interfaces:** `PublicationProcess` запускает отдельный backend с теми же isolated SQL/Git/FS roots, сообщает достижение test failpoint вне HTTP ответа, завершает/запускает процесс. Failpoint enum: after_sql_prepared, after_commit_write, after_staging_ref, after_ref_cas, before_result_sql_commit, before_http_response; дополнительный after_recipe_freeze. Только test injection, production API не включает эти поля.

- [ ] Сначала написать A/B/D/E assertions точно по spec §10: refs/SHA/parent/unchanged main/T2, old/new content+diff, первоначальный C после replay на новом head, payload conflict, конкурентный winner/loser без потери draft. Запустить до готовой связки, зафиксировать конкретный FAIL.
- [ ] Написать C: полный BRD → детерминированный extraction → явный import → три initial API по run/cycle → human publication C0 → три API по C0 → source fragment/evidence check → следующая C1 → прежний snapshot доступен. Не копировать ручные passed из checks.json как результат runtime. Независимые fixture expected IDs/texts/digest и mapping хранятся явно.
- [ ] Написать параметризованный F с реальным kill/restart для всех шести обязательных точек плюс freeze gap; свежая SQL session, два recovery workers, SQL недоступна после CAS. Ожидать один опубликованный C, один parent H, SQL/Git/pins согласованы и current draft сохранён. Исключения в одной session не заменяют процессный crash test.
- [ ] Реализовать только недостающую тестовую инфраструктуру/smoke, выполнить A–F на isolated Compose; сохранить воспроизводимый CLI/curl transcript, refs/log/fsck и journal. Runtime fixtures не импортируют conftest/другой test module; общие helpers в test_helpers. Новый smoke использует test-owned volumes/ports, чужие проекты не останавливает.
- [ ] Обновить техническую документацию по конечным контрактам, backfill/provisioning/recovery и ограничениям. CHANGELOG: user-visible publication/history/source verification/invalidation, без выдуманной версии релиза. PDF workflow не менять; ссылки на первичные PDF сохранять.
- [ ] Выполнить единожды после последних изменений полный требуемый gate: `uv run --locked --project backend python -m tools.quality setup`, затем `uv run --locked --project backend python -m tools.quality full`. Он использует штатный isolated runtime, PostgreSQL, backend/frontend gates, OpenAPI drift, docs и browser checks. Существующие hooks не обходить. Дополнительно включённый publication crash smoke обязан реально выполниться, а не исчезнуть из fast suite.
- [ ] Независимый reviewer проверяет конечный diff, recovery evidence, Domain migration/scope и соответствие spec. Исправить findings с meaningful regressions; повторять только затронутые проверки и полный required gate после конечных исправлений.
- [ ] Будущий commit: `test: verify architecture publication isolation idempotency and crash recovery`. Подготовить один reviewable PR после проверки; merge остаётся у владельца. Не объявлять AC-17 полным без approval/merge следующих этапов.

## 3. Команды и критерий завершения

Targeted integration команды требуют существующего isolated PostgreSQL runtime и установленных locked dependencies; они не переключаются на SQLite при отсутствии БД. Для разработчика полный воспроизводимый вход — штатный quality full, который создаёт изолированную среду через `tools.quality_runtime.isolated_runtime`. При необходимости targeted запуск оборачивается тем же helper, не подключается к пользовательской базе.

| Проверка | Команда/условие |
| --- | --- |
| Типы/формат/архитектура/безопасность/test gates | `uv run --locked --project backend python -m tools.quality full` |
| Новый A–F набор | `uv run --locked --project backend python -m pytest -c backend/pyproject.toml backend/tests/integration/test_pr4b_acceptance.py backend/tests/integration/test_architecture_publication_crashes.py -q` внутри isolated runtime |
| Контракты | `pnpm --dir frontend api:check` |
| Ссылки | `uv run --locked --project backend python -m tools.check_links` в реальном checkout с tracked docs |
| Markdown | `node frontend/node_modules/markdownlint-cli2/markdownlint-cli2-bin.mjs` |
| Documentary example | Существующая проверка `scripts/validate_example.py` через штатные gates; не считать её runtime A–F |
| Git evidence | Полные SHA, parents, refs и `git fsck --full`; один опубликованный commit на O после F/replay |

Приёмка завершена, когда все A–F подтверждены реальными результатами, spec §4 mapping покрыт, semantic not_run честно виден, нарушенная структура и pins не публикуются, а начальные A-01/A-06/A-07 открываются после новой правки и рестарта. Ошибка/непроверенная среда фиксируется явно, не заменяется словом «готово».

## 4. Проверка полноты плана перед утверждением

| Требование спецификации | Шаги плана |
| --- | --- |
| Runtime 1.0 → полный Domain / таблица 1.1 | 1, 4 |
| Workspace/Task/authoritative repository/main SHA | 2, 5, 6 |
| Инвалидация 4A до publish | 3, проверка 6 |
| Подлинные источники и immutable versions | 4, 6 |
| Git layout/history/diff/CAS/locking | 5, 7 |
| Operation Journal/replay/recovery/SQL gap | 6, 8 |
| A-01/A-06/A-07 одной редакции | 4, 7, C в 8 |
| A–F с настоящими хранилищами | 8; отдельные module checks 2–7 |
| Один вертикальный PR, без approval/merge/UI/Qwen | Global Constraints, все задачи |
| Документы, ссылки, независимое ревью | 8, текущая design-only проверка |

Self-review: planned interfaces согласованы со spec; внешние Git эффекты не попадают в StoreContext TX; prerequisites инвалидации/источников предшествуют публикации; Review Focus имеет owning tests. Промежуточные commits не являются отдельными поставками. Независимое ревью и фактические проверки **этих двух документов** фиксируются в spec §13.

До исполнения требуется утверждение владельцем спецификации и этого плана. Выбор способа исполнения не запрашивается вместо предметного утверждения и не разрешает начать реализацию сейчас.
