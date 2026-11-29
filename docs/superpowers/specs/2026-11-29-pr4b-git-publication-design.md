# PR 4B: Git-публикация и восстановление

Дата: 29.11.2026. Статус: **проект для утверждения; реализация не разрешена**.

База исследования: `main`, полный SHA `b58c052fc01fc0602f5b3fde20e01eb29f979271`, merge PR [#22](https://github.com/Volodya1000/SolutionArchitectAI/pull/22). Снимок загружен без `.git`; код, миграции и репозиторий архитектурных данных при подготовке документов не создавались. Все решения ниже — предложения автора спецификации, требующие утверждения этого документа.

## 1. Цель, эталон и граница поставки

Человек публикует конкретную сохранённую версию черновика в ветку задачи, получает постоянный SHA, открывает прежнюю и новую модели и их diff. Повтор и восстановление не создают второго изменения. A-01, A-06 и A-07 читаются из одной зафиксированной редакции, с проверяемыми ссылками на реальные версии документов.

Первичный эталон — [BRD PDF](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/pdf/brd.pdf), особенно FR-06–FR-12, артефакты на с. 7–8, история на с. 10–11 и AC-17 на с. 13; [технические решения PDF](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/pdf/technical-decisions.pdf), с. 2–3: сохраняемый Git, один активный backend writer, Python Domain. [Пример PDF](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/pdf/example.pdf) задаёт смысл ручного эталона; [рекомендации](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/pdf/brd-input-guidelines.pdf) и [шаблон](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/pdf/brd-template.pdf) поясняют входные документы. Они не разрешают объявить ручной пример результатом Qwen или успешной runtime-проверкой.

Обязательные специальные контракты:

- [Roadmap, PR 4B](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/pull-request-roadmap.md#pr-4b-публикация-черновика-в-git-и-восстановление-после-сбоя), [Domain](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/domain-model.md), [Git workflow](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/git-workflow.md), [Persistence](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/persistence.md), [черновики 4A](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/technical/architecture-drafts.md).
- Эталон 1.1: [model](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/model.json), [schema](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/model.schema.json), [objects](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/objects.json), [relationships](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/relationships.json), [requirements/rules](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/requirements.json), [sources](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/sources.json), [decisions](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/decisions.json), [checks](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/checks.json), [views](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/views.json).
- [Полный входной BRD примера](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system.md) и [ожидаемый результат](https://github.com/Volodya1000/SolutionArchitectAI/blob/b58c052fc01fc0602f5b3fde20e01eb29f979271/docs/examples/reporting-system/expected-result.md).

Входит минимальное восстановимое создание задачи/ветки, дополнение Domain для сохранения принятых результатов этапа 3, source pins, публикация, история, API diff и recovery. AC-06, AC-11 и AC-17 остаются **partial**. Полные архитектурные/топологические проверки относятся к следующим этапам; здесь есть реальные проверки структуры и источников и явные `not_run` для остальных.

Не входят графический редактор, визуальный diff, финальное согласование, merge в main, GitLab/GitHub PR/MR, автоматическая публикация ИИ, новый эксперимент с Qwen, новый агент проектирования, полный экспорт A-02–A-05. Никакого автоматического commit из сохранения черновика, worker анализа или восстановления ещё не запрошенной человеком публикации.

## 2. Проверенное состояние 4A и варианты

Изучены `domain/architecture/{model,commands,operations,validation}.py`, `ArchitectureService`, протоколы и DTO, `persistence/architecture/{store,models,codec,canonical}.py`, `StoreContext`, DI и HTTP-маршруты. Пути в разделе 14 и плане относительны корню исходного проекта.

Сейчас `ProjectRow` содержит лишь `id/title`; `TaskRow` — `id/project_id/title`. `ArchitectureModel.workspace_id` импортируется без сверки с задачей. `ClarificationProvider.actor_context` фиксирует `DEFAULT_TASK_ID`; текущая проверка равенства task_id не позволяет штатно работать с двумя задачами. `ArchitectureStore` уже сохраняет неизменяемые версии, исходные байты, диагностику и последнюю корректную редакцию с optimistic version. Это сохраняется.

`RenameObject` сбрасывает только собственные quality/approval. `PutObject` вызывает инвалидацию лишь при изменении kind/attributes/owner/storage; имя в сравнение не входит. `invalidate_object_dependents` проходит один уровень owner/storage и непосредственно связанные отношения; зависимость через `interaction_id`, дальнейшие цепочки, checks и решения не покрыты. `PutRelationship`/`SetRelationshipTarget` не инвалидируют зависимые потоки. Импорт может обойти эти команды. Исправление обязательно **до первой Git-публикации**.

Рассмотрены варианты:

| Вариант | Свойства | Решение |
| --- | --- | --- |
| Локальный bare Git + SQL Operation Journal + staging ref + CAS | Соответствует существующим Git volume и одному активному backend; нет checkout-конкуренции; recovery обязан сверять два хранилища | Рекомендуется |
| SQL как единственное хранилище редакций, Git экспортировать позднее | Проще транзакции, но не даёт требуемую авторитетную Git-историю и приёмку 4B | Отклонён |
| Удалённый Git provider и PR/MR | Дополнительные полномочия, сеть и восстановление удалённых эффектов без нужного MVP-результата | За границей |

Рекомендуется **один PR, законченный вертикальный срез**. Workspace, недостающие предметные данные и журнал — условия достоверной публикации, а не независимые поставки. Задачи плана — внутренние проверяемые шаги одного PR. Если при реализации обнаружится новая независимая функциональность, её следует исключить или отдельно согласовать, а не выпускать небезопасный промежуточный publish.

## 3. Авторитетная область Workspace → Project → Task

```mermaid
erDiagram
    WORKSPACE ||--o{ PROJECT : contains
    PROJECT ||--o{ TASK : contains
    WORKSPACE ||--|| WORKSPACE_REPOSITORY : owns
    TASK ||--o{ DRAFT_REVISION : edits
    TASK ||--o{ ARCHITECTURE_OPERATION : journals
    ARCHITECTURE_OPERATION ||--o{ SOURCE_RESERVATION : retains
    WORKSPACE {
        uuid id PK
        string title
    }
    PROJECT {
        uuid id PK
        uuid workspace_id FK
        string title
    }
    TASK {
        uuid id PK
        uuid project_id FK
        string base_main_sha
        string branch_ref
        string git_state
    }
    WORKSPACE_REPOSITORY {
        uuid workspace_id PK
        uuid repository_id UK
        string object_format
    }
```

Workspace и связи — в PostgreSQL. `Project.workspace_id NOT NULL` — FK, перемещение проекта/задачи в другой Workspace после создания запрещено. `workspace_repositories` содержит внутренний неизменяемый `repository_id`, `object_format=sha1`, состояние provisioning. Реальный путь вычисляется **только сервером**: `Settings.git.root / <repository_id>.git`. Клиент не передаёт путь, URL, Git config, ref, repository_id или автора.

В локальном MVP настройки `local_actor` дополняются серверным `workspace_id`. Локальный архитектор имеет доступ к проектам/задачам этого Workspace; `can_write` остаётся существующим переключателем записи. Это явное расширение прежнего режима одной задачи, а не production IAM. Для архитектурных task routes сервер разрешает task → project → workspace в БД, сверяет настроенный Workspace и строит существующий `ActorContext` с task_id выбранной задачи. Dishka даёт фабрику task-bound сервисов/StoreContext, а не изменяет глобальный APP-scoped actor под запрос. Старые маршруты чата/анализа с областью по умолчанию сохраняют свой контракт; перенаправление их на произвольные задачи в 4B не требуется. Вторая задача доступна через новые task/architecture routes.

Чужая/несуществующая область возвращает 404, запрет записи в своей — 403. Проверка выполняется в сервисе и SQL store. Recovery использует внутреннюю служебную область из записи журнала, не HTTP-параметры и не действующего пользователя; это завершение ранее разрешённого intent, автор остаётся первоначальным. Права повторно проверяются перед выдачей HTTP-результата, но изменение `can_write` после CAS не отменяет фактически опубликованный commit.

Импорт с несовпадающим `workspace_id` сохраняется как ошибочный черновик с `workspace_mismatch` и исходными байтами; `last_valid` не продвигается. Сервер не переписывает ID молча и никогда не выбирает по нему репозиторий. Перед publish эта проверка повторяется. Исторический импорт 4A с чужим ID остаётся читаемым, но непубликуемым. Для примера Workspace назначается серверной административной конфигурацией, а не берётся из model.json.

### 3.1. Создание задачи и исходный main

`CreateTask(project_id, operation_id, title)` — явная команда локального человека. Task UUID назначается сервером один раз и фиксируется в SQL intent. Единственное имя ветки — `refs/heads/task/<canonical-lowercase-task-uuid>`; уникальность `(repository_id, branch_ref)`, принадлежность проверяется по SQL. Совпавшая внешняя ветка без принадлежащего ей intent не присваивается задаче даже при одинаковом SHA.

1. Под блокировкой repo прочитать полный M из `refs/heads/main`, восстановить и структурно проверить его модель и Workspace. Сохранить SQL intent, task UUID, M и branch_ref; задача имеет `git_state=initializing`.
2. Git ref transaction: `verify refs/heads/main M` и `create refs/heads/task/<id> M` атомарно. Так смена main между чтением и созданием не пройдёт. Создание не имеет commit; стадия `git_prepared` означает проверенную инструкцию ref transaction.
3. После подтверждённого ref записать `base_main_sha=M`, `head_sha=M`, `git_state=ready` в SQL. Повтор intent проверяет существующий ref, не выбирает новый M. При сбое после создания ref recovery проверяет соответствие M и владение intent и завершает SQL.
4. Если проверка main не прошла до создания ветки — завершить operation конфликтом `main_changed`; новая попытка человека с новым operation_id заново читает main. Не перебазировать исходный intent молча. `base_main_sha` после успеха неизменяем.

Публиковать и редактировать Git-связанный черновик можно только для `ready` task. Начальный черновик — полный каталог из M, selected IDs/область задачи — ссылки на него. Ветки — Git-снимки общего каталога с теми же ID; новый корпоративный объект не создаётся для каждой задачи.

### 3.2. Bootstrap и совместимость существующей БД

Миграция схемы создаёт Workspace и связывает существующие проекты с явно настроенным локальным Workspace; при неоднозначной конфигурации завершение backfill блокируется диагностикой. Она **не создаёт Git и не коммитит данные**. Существующие задачи получают `git_state=uninitialized`, SHA/ref пусты; сохранённые черновики и run IDs не переписываются.

Отдельная административная команда provisioning после утверждения и реализации создаёт один bare repo с `main`: пустая структурно корректная модель данного серверного Workspace, deterministic seed commit без approval. Это инфраструктурная инициализация, не согласование архитектуры. Существующий репозиторий не перезаписывается; проверяются manifest и Workspace. Явная команда инициализации старой задачи применяет тот же журнал/ref-протокол. Импорт черновика и его публикация остаются отдельными действиями человека. Начальный корпоративный каталог при необходимости загружается согласованным seed, а не выводится из клиентского пути.

## 4. Полнота Domain: соответствие эталону 1.1

Не следует объявлять runtime 1.0 реализацией формата документарного 1.1. Предлагается runtime `format_id=saa-runtime`, `schema_version=1.1`, отдельный от документарного `record_type` формата. Git layout имеет собственный `layout_version=1`. Python dataclasses/enums и domain-валидаторы остаются источником логики. JSON Schema эталона не генерирует Domain и не обязана принимать расширенный runtime-файл.

| Поле/сущность эталона 1.1 | Domain/контур 4A | Предлагаемое представление | Миграция/ограничение |
| --- | --- | --- | --- |
| model.workspace_id | UUID есть, полномочия не проверены | UUID + серверный Workspace scope | Проверять при импорте/публикации; не исправлять подмену |
| model.name, scope_name, context | Только name, selected_object_ids | name пространства; `TaskArchitectureScope(task_id, name, context, selected_object_ids)` | Старое name сохраняется; scope получает имя задачи из БД, context пуст до явного заполнения |
| model.files / record_type / $schema | Один runtime JSON 1.0 | Серверный manifest layout v1 и типизированные records | Отдельный codec; произвольные пути из JSON не исполняются |
| objects[].id/alias/kind | UUID/name/ObjectKind | UUID прежний; отдельный alias; типизированный ObjectKind | Alias не заменяет ID; старые объекты без alias сохраняют None |
| objects.properties | attributes + name | Существующие Attribute и name, без потери исходных свойств | Явный mapping `название→name`; остальные ключи сохраняются; новые пользовательские имена не меняют alias |
| objects.platform_id | Нет отдельного поля; в fixture может быть attribute | `platform_id: UUID \| None`, проверка ссылки и типа | Извлечь известный legacy attribute с проверкой противоречий; не угадывать по названию |
| owner_id/storage_id | Есть | Существующие ссылки | Добавить platform в uses/invalidation; ID не переназначаются |
| relationships data_ids/interface_id/interaction_id | Есть в semantics | Существующие поля; ссылочная целостность и зависимость через interaction | Направление data flow не выводить из инициатора; сохранять access read/write отдельно |
| requirements[].id/kind/text/status/source_id | В агрегате нет; `RequirementView` и источники есть в SQL этапа 2/3 | `Requirement(id: UUID, revision: int, code: str \| None, category, original_text, normalized_text, status, evidence, coverage)` | UUID существующего RequirementView сохраняется; R-01/N-01 — отображаемые codes, не новые runtime PK; nonfunctional явно maps в non_functional |
| requirements.rules[] | Самостоятельной ArchitectureRule нет | `ArchitectureRule(id: UUID, revision, code, text, summary, mandatory, exceptions, evidence, formalization)` | SEC/ARCH/VIEW code сохраняется; UUID назначается приложением и mapping сохраняется; текст не становится исполняемым кодом |
| Rule exceptions и область | Нет | Типизированные исключения с областью/основанием; formalization optional, default not_run | Пустой набор не даёт исключений. Новая логика правил не входит в 4B |
| checks[].id/subject/basis/result/details/quality | Есть лишь структурный ValidationResult и агрегатный Quality | `CheckResult` + `CheckReport(method, approval, check_ids)`; result enum passed/violation/not_applicable/not_run | Исторический ручной результат импортировать с method=documentary_manual и не выдавать за runtime; отдельные runtime structure/source checks |
| Check inputs/область/версия checker | В эталоне частично prose, в runtime нет | subject refs с ревизиями, source/rule refs, input_digest, validator_id/version, evaluated_scope, current/stale, origin | Legacy без входов — stale/needs_review; не синтезировать passed |
| quality.status/basis/check_ids | status/basis есть, check_ids нет | Существующий Quality + check_ids и input_digest | Старые quality без проверяемых inputs теряют актуальность; независимая историческая диагностика остаётся |
| Decision.status | Нет; есть только Approval | `DecisionStatus(proposed, accepted, rejected, superseded)` независимо от Approval | Старый статус unknown не выводится из approval: миграция в proposed с пояснением; подтверждённые решения этапа 3 импортируются по реальной записи |
| Decision.author/basis/source_ids | В Provenance | Сохранить Provenance; добавить типизированные requirement_refs/rule_refs/subject_refs | Существующие строки basis сохраняются; не парсить prose как полномочия или единственную трассировку |
| ApprovalStatus | not_requested/requested/approved/rejected | not_requested/pending/approved/rejected/stale | requested→pending; старое approved без точных inputs→stale; публикация не выставляет approved |
| sources alias/media_type/size_bytes | Source содержит id/document_id/version_id/sha256/path/section | Дополнить metadata, `fragment_id`, `SourceLocator`, quote, parser_version/parse_digest | Реальные metadata получать из DocumentStore/FileStorage; старый section не доказывает fragment |
| document_id/version_id | Строки, в эталоне symbolic/hash IDs | Runtime SourcePin использует UUID file_id/version_id существующего контура; внешние ID — display metadata | Явный import mapping внешних IDs к загруженным immutable версиям; не принимать `sha256:...` за существующую runtime-версию |
| Provenance source_ids/тип/автор/основания/фрагмент | kind/author/source_ids/basis/fragment есть | Сохранить + типизированные requirement/rule/decision refs с ревизиями | Словарь перевода русских маркеров зафиксировать в adapter; происхождение не меняется при переименовании |
| views renderer/notation_type/access_mode/label template | Layout/Include есть, часть renderer в attributes/style fixture | Явный renderer profile, node notation_type/template/alias/wrap; edge notation_type/access_mode; прежний layout | Поля не терять при round-trip; ручные координаты 4A не подменять auto layout эталона |
| views folders/scale/groups/references | Есть | Существующие структуры + renderer profile | Порядок tree/points смысловой, не сортировать; Include не копирует предметные объекты |
| A-01 вопросы/ответы/допущения и A-07 риски | В SQL этапа 3, отсутствуют в ArchitectureModel | Frozen `AnalysisSnapshot` с выбранными Requirement revisions, вопросами, ответами, принятыми допущениями, рисками и source checks | Сохранять существующие UUID, revision, actor/time и связи; не обращаться к latest SQL при чтении старого Git SHA |

Runtime 1.0 остаётся читаемым. Decode выполняет чистую версионированную миграцию в Python-объекты; исходные raw bytes/исторический validation не меняются. Новая запись создаёт новую immutable draft revision 1.1. Новые коллекции пусты, отсутствующие metadata обозначаются как непроверенные, а не вымышляются. Если source pin нельзя связать с реальным документом, пользователь отдельно загружает оригинал и явно связывает его с ID источника. Требования, правила и результаты нельзя восстановить из старого JSON 4A, потому их добавляет явный import-analysis/импорт полного комплекта. Пустой реестр допустим только для действительно пустой области, не как успешный перенос анализа.

Текущий `RequirementView` не имеет поля revision: его UUID сохраняется, но revision **назначается сервером впервые**, а не переносится из несуществующего поля. В SQL добавить immutable registry `(workspace_id, requirement_id, revision, content_digest, canonical_content)` и mapping `(task_id, run_id, cycle, resume_version, requirement_id) → revision`. Первый принятый импорт получает revision=1; совпадение digest с последней зарегистрированной редакцией — no-op; изменение category/original_text/normalized_text/status/evidence (включая document/version/hash/fragment/locator/quote) или coverage даёт max(revision)+1 под row lock. Изменение только порядка множеств не меняет digest. Возврат к старому содержанию после иной редакции создаёт новую revision; повтор старого snapshot использует его сохранённый mapping, не распределяет версии заново. Codes входят в содержимое; author/time операции — отдельные metadata. Новая evidence при прежнем тексте тоже инвалидирует зависимые результаты. Импорт/Git decode не перенумеровывает уже зарегистрированные revision; коллизия ID/revision с другим содержанием диагностируется. Для новых ArchitectureRule действует тот же registry-принцип, с digest текста/mandatory/exceptions/formalization/evidence.

### 4.1. Начальные A-01, A-06, A-07 одной редакции

`POST /api/tasks/{task_id}/architecture-draft/import-analysis` получает `operation_id`, `expected_version`, `run_id`, `expected_cycle`, `expected_resume_version`. Человек явно выбирает сохранённый анализ/цикл. Сервер читает через существующие extraction/clarification stores согласованный immutable набор, проверяет его принадлежность задаче и версии. Невыполненный/частичный анализ или сменившийся цикл получает конфликт; это не повод незаметно выбрать latest. Повтор команды возвращает ту же draft revision, иной payload конфликтует. Запись снимка, mapping и новой draft revision атомарна через один `StoreContext[ArchitectureStore]` с расширенными запросами, без вложенных независимых SQL commits.

`AnalysisSnapshot` содержит run_id/cycle/resume_version, digest набора, ссылки на Requirement UUID/revision, frozen вопросы/ответы/решения/риски с исходными IDs и сведения о проверке evidence. Существующие SQL DTO отображаются явно в Domain, а не импортируются Domain-слоем. Начальный A-06 содержит только явно выбранные факты/объекты; новые проектные сервисы автоматически не придумываются. Результат источников из анализа переносится как именованный check с его method; перед publish дополнительно выполняется реальная проверка pins.

API по run_id возвращает начальный снимок, привязанный к immutable `(task_id, draft_version)`. Сам run_id не выбирает меняющийся черновик. Три ответа содержат один `revision` envelope: kind=draft/git, task_id, draft_version, model_digest, analysis_id/cycle, artifact_version; commit_sha допустим внутри envelope только при kind=git и digest именно этого commit. По явному SHA все проекции строятся только из восстановленного Domain этого SHA. Анализ/цикл в Git хранит выбранные версии и записи целиком, поэтому история не зависит от позднего изменения SQL-таблиц. Повторный import того же цикла не меняет первоначальную привязку; новый цикл — отдельная запись.

Подготовка публикации может добавить результаты фактической проверки pins и снять устаревшие качества; это **другой immutable кандидат**, а не скрытое изменение draft v. Journal хранит `candidate_id=operation_id`, `selected_draft_digest` и `published_model_digest`; FrozenCommit.model_digest равен второму. Исходная draft revision не переписывается. API по run/cycle всегда сохраняет первоначальный draft envelope и отдельно возвращает `publications[]` с candidate_id, commit_sha и published_model_digest; он не ставит SHA обогащённого кандидата рядом с digest исходного draft. Три API по C0 возвращают один Git envelope/digest и включают publication source checks; исходные записи анализа и их IDs в них сохранены. `candidate_digest` далее означает published_model_digest, а не selected_draft_digest.

### 4.2. Инвалидация до публикации

Единая чистая domain-функция вычисляет изменение и обратное транзитивное замыкание зависимостей. Рёбра: owner/storage/platform, концы/данные/interface/interaction отношений, provenance и typed requirement/rule/decision refs, subject/input refs checks, scope и references видов. Она используется командами, import-analysis и сравнением old/new при обычном импорте. Нельзя обойти инвалидацию присланными `quality=confirmed`/`approval=approved`. Подписи из UI не являются подтверждением человека.

Изменение общего имени/свойства инвалидирует себя и checks/решения, зависящие от этих входов; interface → interaction → data_flow обходится до fixed point, циклы не зацикливают алгоритм. При неизвестной детализации legacy check инвалидируется весь его заявленный scope, но независимые scopes сохраняются. Старый result/details остаётся с `stale`, current quality становится needs_review, прежнее pending/approved — stale. Accepted Decision не превращается в proposed только из-за инвалидации: его статус решения и актуальность обоснования независимы. Незатронутые результаты/решения не меняются.

Локальное перемещение узла инвалидирует только layout/renderer-dependent checks и разрешение на точный tree, а не доказательство source pin или независимого семантического check. Полный tree всегда меняется; финального approval API в 4B нет. Исторические версии не модифицируются. Перед publish дополнительно сверить input digests текущих checks и снять недостоверную актуальность.

## 5. Проверка source pins и удержание версий

Используются существующие `DocumentStore`, `DocumentService`, `FileStorage.read(storage_key, size, digest)`, сохранённый `ParsedDocument`, `parse_digest`, `SourceLocator` и evidence validators. Новый use case `verify_source_pins(scope, pins)` координирует их; второго файлового хранилища не вводится.

Проверять каждый pin в кандидате, в том числе источники требований/правил, provenance, решений и retained AnalysisSnapshot:

1. По реальному version UUID загрузить завершённую DocumentVersion из серверного реестра. Проверить `file_id == document_id`, Workspace через task/project владельца, размер, MIME и SHA против pin. Внутри одного Workspace разрешено чтение pinned источника другой задачи общего каталога; это отдельный узкий workspace-authorized read, не отключение task-защиты существующих document routes. За пределы Workspace доступа нет.
2. Взять storage_key только из записи сервера. `path/section` в JSON — отображаемые сведения, не путь для чтения filesystem/сети. Прочитать оригинальные байты через FileStorage, реально пересчитать SHA-256 и размер; недоступность/повреждение не выдаётся за успех.
3. Загрузить сохранённый parse нужной версии, проверить parse_digest, parser_version, file/version/hash. Найти fragment_id, проверить точное совпадение SourceLocator с реестром и допустимость его диапазона. Сопоставить quote с этим фрагментом существующей версионированной нормализацией evidence. Одна строка section или цитата из другого фрагмента недостаточна. Unsupported locator/parser — `source_pin_unverifiable`, не passed.
4. Вернуть типизированный SourceVerification с refs/fragment/locator, checker version, input digest, result/details. Сохранить его в том же публикуемом кандидате A-07. Проверка подтверждает происхождение, а не смысл архитектуры.
5. В SQL prepared зарезервировать каждую версию для operation_id; completion переводит reservations в постоянные pins `(repository_id, commit_sha, version_id)`. Reservations и pins защищают originals, parse и fragments от удаления/GC. На recovery они не освобождаются до выяснения исхода.

Проверка выполняется после reservation, до Git mutation. Если версия уже недоступна до reservation — публикация не готова, Git не меняется. Схема допускает durable prepared с ещё не готовым commit recipe; готовность отмечает `inputs_ready`. Только когда все pins реально проверены, кандидат заморожен, manifest/commit recipe и planned_sha записаны отдельной короткой SQL-транзакцией, разрешаются Git записи. На recovery при `inputs_ready=false` повторяется только подготовка/проверка; Git ещё не затронут. Наличие planned_sha после freeze исключает изменение байтов/даты на повторе.

Структурная ошибка/неподтверждаемый source pin блокируют публикацию и оставляют черновик. Временная недоступность FileStorage — retryable 503/202 pending. Обязательное архитектурное правило `not_run` или доказанное семантическое нарушение не запрещает промежуточный commit. Результаты эталона `method=Ручная проверка...` не получают runtime `passed` автоматически. Смена BRD создаёт новую версию; старый pin продолжает вести к прежнему оригиналу, а не к latest.

## 6. Git-репозиторий и ArchitectureRepository

Один bare repo на Workspace в существующем `/data/git` volume, `object_format=sha1`; Git CLI устанавливается в backend image. Отдельных репозиториев на проекты/задачи и рабочих деревьев нет. Только обычные blobs/tree/commit и refs. Не используются hooks, filters, remotes или внешние URL из модели. Файлы — только regular `100644`, фиксированный allowlist layout, UUID-сегменты имён; symlink/submodule и произвольный manifest path отклоняются.

```text
<git.root>/<repository_id>.git/          # bare Git, не директория JSON checkout
  refs/heads/main                       # только чтение приложением после bootstrap
  refs/heads/task/<task-uuid>
  refs/operations/<operation-uuid>       # staging ref
  refs/revisions/<commit-sha>            # удержание опубликованной истории

Содержимое commit tree:
  model.json                            # format_id/schema/layout/workspace/name, fixed indexes
  objects/<uuid>.json
  relationships/<uuid>.json
  requirements/<uuid>.json
  rules/<uuid>.json
  sources/<uuid>.json
  decisions/<uuid>.json
  checks/<uuid>.json
  check-reports/<uuid>.json
  analyses/<run-uuid>/<cycle>.json       # frozen выбранные записи анализа
  scopes/<task-uuid>.json
  views/<uuid>.json
  view-tree.json
```

Эталон использует aggregate files `objects.json` и т. п.; технический Domain рекомендует per-ID раскладку. Здесь выбран per-ID layout с явным mapping всех полей. `model.json` содержит фиксированные индексы IDs/версий, без произвольных путей. Document originals остаются в FileStorage. `.puml`/SVG можно добавить позднее как проекции, без смены источника предметной логики. Сериализатор: UTF-8, два пробела, sorted keys, LF + завершающий LF; каталоги и множества ссылок по ID; tree order/точки линий не сортируются. Никаких новых now() при повторном encode.

### 6.1. Порт и DTO

`application/protocols/architecture_protocols.py` расширяется портом `ArchitectureRepository`; существующие ArchitectureStore/Codec не заменяются. Python Domain передаётся отдельно от Git metadata. Типизированные значения: `RepositoryScope(workspace_id, repository_id)`, `RevisionSelector(sha)`, `Revision(sha, tree_sha, parent_shas, model)`, `ModelDiff(from_sha, to_sha, files, entities)`, `FrozenCommit(operation_id, expected_head, files, tree_sha, commit_bytes, planned_sha, payload_digest, model_digest)`.

| Метод порта | Контракт |
| --- | --- |
| `read_head(scope, branch_ref) -> str` | Полный SHA, ref из серверного TaskBinding |
| `read_revision(scope, sha) -> Revision` | Только полный SHA; восстановить codec + Domain, сверить Workspace; не checkout |
| `create_task_branch(scope, branch_ref, base_main_sha, operation_id) -> str` | Atomic verify main + create task; существующая ref требует сверки intent |
| `plan_commit(scope, model, metadata) -> FrozenCommit` | Чистое вычисление канонических blobs/trees и commit bytes/OID без записи Git; metadata заморожены в SQL |
| `commit_changes(scope, frozen) -> str` | Записать ровно запланированные blobs/tree/commit, проверить OID, создать/сверить staging ref; **не продвигать task ref** |
| `publish_ref(scope, branch_ref, expected_head, result_sha) -> PublishRefResult` | CAS; task ref и retention ref обновляются одной Git ref transaction |
| `diff(scope, from_sha, to_sha) -> ModelDiff` | Структурированные added/changed/deleted по ID и список текстовых файлов, без визуального UI |
| `inspect_operation(scope, binding, frozen) -> PublicationEvidence` | Проверить commit metadata/tree/parent/digest, staging/current head/ancestry; не доверять одному trailer |

`inspect_merge` документирован в общем порте будущего workflow, но в 4B не реализуется заглушкой и не нужен публичному API. Git-адаптер не координирует SQL и не является application service.

Commit имеет единственного родителя `expected_head`. Автор ID/name берётся с сервера; Git email детерминированный локальный по actor UUID. Committer — сервер, время/zone фиксируются один раз в SQL. Message содержит reason и trailers operation_id, scope, draft_version, payload_digest, model_digest, serializer_version. Время и reason входят в frozen recipe, управление timestamp при retry запрещено. Ни trailer, ни commit не являются Approval.

Bare adapter использует plumbing с `subprocess` argv без shell: blob/tree objects, commit bytes через `hash-object -t commit -w --stdin`, ref transaction через `update-ref --stdin`. Алгоритм Git object hash `sha1(type + space + decimal_size + NUL + bytes)` и tree ordering проверяются против настоящего Git. Одни bytes всегда дают тот же OID даже после удаления недостижимого объекта. Создание commit между SQL стадиями не приводит к иному коммиту на retry.

### 6.2. Блокировки и чтение истории

Один активный backend, как в PDF; дополнительно межпроцессная OS-блокировка на repo в Git volume, вне object database. Она охватывает сверку активного intent, короткие SQL-фазы, Git writes/ref CAS; никаких сетевых LLM вызовов под ней. Срок ожидания ограничен, занятая публикация даёт 409 `publication_busy`, черновик сохраняется. Git timeout не означает rollback. Async event loop не блокируется: файловый lock/Git операции выполняются через ограниченный thread/subprocess adapter.

В БД — partial unique active operation на `(repository_id, branch_ref)`, row locks Task/operation в коротких транзакциях и UNIQUE idempotency key. На перезапуске сначала согласовать pending этого repo, лишь затем новую запись в затронутую ветку. Потеря OS lock при crash безопасна: durable reservation остаётся. Внешний writer не обязан уважать lock, поэтому CAS обязателен. Не поддерживается multi-node writable Git volume в 4B.

`publish_ref` атомарно обновляет `task` H→C и создаёт `refs/revisions/C=C`; staging остаётся до SQL completion. Старые опубликованные commits удерживаются retention refs; нет зависимости только от reflog. Исторический API проверяет принадлежность SHA истории данной задачи/её base либо зарегистрированной публикации; знание SHA не даёт доступ к чужому Workspace. Произвольные ref expressions, abbreviated SHA и revspec отклоняются. Для истории, переписанной внешним Git, зарегистрированные публикации остаются читаемыми, но новая запись блокируется до сверки.

## 7. Operation Journal и транзакционные границы

Расширить существующий ArchitectureStore SQL-операциями; не создавать параллельный универсальный UoW/framework. `SqlAlchemyStoreContext.open()` уже начинает/фиксирует транзакцию и имеет 5-секундный timeout: Git/FileStorage вызовы **не выполнять внутри открытой SQL-транзакции**. Архитектурный журнал отдельный от журналов upload/clarification/extraction, потому что его внешний эффект — ref CAS. Общую кодовую базу чужих журналов не переписывать.

### 7.1. Запись операции

| Поле/ограничение | Содержание |
| --- | --- |
| operation_id | UUID команды клиента; UNIQUE `(workspace_id, operation_id)` для всех architecture command kinds |
| scope | workspace_id, repository_id, project_id, task_id, branch_ref, command_kind; проверяется сервером |
| payload_digest | SHA-256 версионированного canonical command envelope; включает scope/kind, draft_version, expected_head, reason, actor_id, selected analysis refs |
| draft_version / candidate_digest | Immutable выбранная версия + SHA-256 canonical model bytes; FK на draft revision, не только current pointer |
| expected_head / base_main_sha | Полные SHA; parent кандидата — expected_head; M задачи хранится отдельно |
| actor_id/name / reason | Серверный автор, причина человека, frozen время/committer |
| stage | prepared → git_prepared → git_published → completed |
| outcome / recovery_status | pending/succeeded/conflict/rejected; ready/retryable/reconciliation_required, diagnostic; это не фиктивный completed-success |
| inputs_ready / frozen payload | Canonical files manifest/blob bytes или восстанавливаемые immutable bytes; codec/layout/checker versions; commit_bytes, planned_sha, tree_sha после freeze |
| staging_ref | `refs/operations/<operation_id>` в серверно выбранном repo; immutable значение planned_sha |
| result / result_sha | Точный HTTP status/body результата, C, tree, version; присутствуют при completed |
| source reservations/pins | Version UUID + FK, operation reservation до Git, permanent commit pin после completion |
| timestamps / attempts | Для диагностики, не пересериализации модели; initial commit timestamp не меняется |

`payload_digest` — digest намерения, `candidate_digest` — content, `tree_sha` — Git tree, `planned_sha` — commit. Их не смешивать. Frozen модель включает созданные source checks; они детерминированны по входам/версиям validators. При смене версии кода recovery использует сохранённые bytes, а не новый serializer. Изменение reason/version/head/actor/scope с тем же ключом даёт 409 `operation_payload_conflict`, даже если модель совпала. Проверка существующего operation идёт **до проверки текущего draft/head** после проверки доступа; поэтому completed replay возвращает первоначальный C, даже если ветка уже ушла вперёд.

Команда публикации требует `draft_version == current.version` в момент SQL prepared. Выбран строгий вариант: устаревший черновик получает 409 `draft_version_conflict`. После prepared новая правка не меняет замороженный snapshot: публикуется именно выбранная версия, более новый черновик сохраняется. Completion не перемещает current draft pointer назад и не помечает новую версию опубликованной. В метаданных отдельно есть `published_draft_version`/`published_head`; несоответствие видно API. Новый draft при создании фиксирует `base_head`; публикация требует равенства его базы expected_head. Новые изменения после публикации создают следующую версию с новым base; перенос уже существующей непубликованной правки на новый head требует явной команды человека с проверкой diff, без автоматического rebase.

Для такого переноса определена SQL-only команда `AcceptDraftBase(operation_id, expected_version, old_base, new_head, reviewed_diff_digest)`. Перед ней `GET architecture-draft/base-review?head={sha}` возвращает полный diff нового head → текущего draft (включая удаления), old_base, draft digest и server-computed review digest над scope/version/old_base/new_head/двумя model digest/diff. Человек принимает **весь показанный snapshot как следующее содержимое**; это не Git merge/rebase и не автоматическое разрешение конфликтов. Под repo lock проверить отсутствие active publication/reconciliation, текущие version/base/head и заново вычислить review digest; изменение любого входа даёт 409. Одна SQL TX создаёт новую immutable draft revision с base=new_head, тем же выбранным содержимым и повторной инвалидацией относительно new_head, сохраняет идемпотентный result; прежняя версия остаётся. Git не меняется. Для предотвращения незаметного удаления изменений нового head review обязательно показывает все добавления/удаления/изменения, digest не является доказательством approval. Replay возвращает прежнюю новую draft revision, иной payload конфликтует.

### 7.2. Успешная публикация

```mermaid
sequenceDiagram
    actor Human as Архитектор
    participant API
    participant SQL as PostgreSQL / ArchitectureStore
    participant FS as DocumentService / FileStorage
    participant Git as Bare Git
    Human->>API: publish(op, draft_version, expected_head, reason)
    API->>SQL: authorize scope, lookup op before current head/version
    SQL-->>API: replay result or new intent
    API->>Git: acquire repo lock, inspect pending/head
    API->>SQL: TX1 prepared + snapshot + source reservations
    SQL-->>API: COMMIT
    API->>FS: verify version, bytes, hash, fragment, locator
    API->>API: structure + invalidation + freeze exact commit recipe
    API->>SQL: TX2 inputs_ready + files/tree/commit bytes/planned C
    SQL-->>API: COMMIT
    API->>Git: write objects C; create staging ref -> C
    API->>SQL: TX3 git_prepared, C/tree/staging
    SQL-->>API: COMMIT
    API->>Git: atomic CAS task H -> C + retention ref C
    API->>SQL: TX4 git_published (verified evidence)
    SQL-->>API: COMMIT
    API->>SQL: TX5 completed + task binding + permanent pins + exact result
    SQL-->>API: COMMIT
    API->>Git: delete staging with expected C
    API-->>Human: 200, original C/tree/version/op
```

TX1 проверяет текущую версию, task/base binding, original command digest и выделяет активную reservation. Decode/синхронная структурная проверка происходит до Git mutation; ошибки оставляют сохранённый черновик, операция завершается rejected с диагностикой. Валидация повторяется по реальному кандидату, а не доверяет сохранённому флагу `valid=true`.

HTTP disconnect не удаляет intent и не запускает второй worker. Короткая critical section защищена от request cancellation; worker/recovery продолжает ранее авторизованную операцию. Shutdown пытается закончить bounded section, затем оставляет durable pending. 200 выдаётся только после SQL completed; 202 с operation URL означает принятый pending intent, а не успех. Если SQL недоступен после CAS и даже ответ 202 невозможен — 503 с известным operation_id; клиент читает GET/retry тем же ключом.

`files_ready` из общего persistence-протокола здесь не отдельная стадия: публикация не загружает новые binaries, использует уже завершённые upload operations. Готовность reservations и проверенных pins отражается `inputs_ready` внутри prepared.

## 8. Восстановление: продолжить подтверждённые стадии

Recovery вызывается при startup и периодически для pending, а также при повторе команды. Он не зависит от latest draft или результатов новой LLM. Под repo lock и SQL operation guard прочитать journal, staging, planned commit, task ref и retention ref. Проверить repo/workspace, точные bytes/tree, parent H, operation metadata, payload/candidate digest. Одного совпадения operation_id в message недостаточно.

| Точка отказа | Состояние после restart | Действие и доказательство |
| --- | --- | --- |
| После SQL prepared до freeze | Intent/reservations есть, Git не менялся | Продолжить проверки immutable draft/source; зафиксировать recipe; на конфликте закончить rejected, не трогать Git |
| После freeze / после создания commit до записи SQL SHA | planned C и bytes уже в SQL; commit может быть недостижимым | Проверить C через cat-file; при отсутствии восстановить те же bytes с тем же C; не делать новый commit с now() |
| После создания staging ref до SQL git_prepared | staging→C, SQL ещё prepared | Сверить C/tree/parent/digests; записать git_prepared, продолжить |
| После git_prepared до CAS | task ещё H, staging→C | Если ref==H, выполнить CAS H→C один раз; иной ref требует анализа исхода |
| После CAS до SQL git_published | task==C либо потомок C, retention→C; SQL отстал | Сверить C и ancestry, записать git_published; **не повторять commit/CAS на новый head** |
| До фиксации итогового SQL | git_published либо отставшая стадия, Git содержит C | Одной TX завершить result/task metadata/pins; не отзывать публикацию |
| После SQL completed до HTTP response | Всё сохранено, клиент не знает C | GET/replay возвращает первоначальный result/C до проверки нового head/version |
| После completion до удаления staging | Лишняя staging, retention есть | Удалить staging CAS только с ожидаемым C; outcome не меняется |
| Git ref ушёл на D, C — предок D | Наш результат действительно опубликован | Завершить исходную operation с C; task observed head сверить отдельно, не записывать C поверх D |
| Git ref D, C не предок D | Конкурент/внешняя запись или rewrite | Если есть атомарно созданная retention C и валидная evidence прежнего publish — записать факт C, пометить branch reconciliation_required; иначе исход неоднозначен, блокировать новую запись |
| Staging/retention указывает на иной объект, commit не совпал, repo потерян | Нарушена целостность/данные | reconciliation_required, диагностика, ни force reset, ни слепой retry |

Если C никогда не был опубликован, task!=H и проверка не нашла доказательств публикации — completed outcome=conflict, черновик не удаляется. Подготовленный losing commit не считается опубликованным. При неоднозначном исходе нельзя объявлять conflict как доказанный rollback: оставить pending/reconciliation_required. Для внешнего ref advance исходный C ищется в истории, но неоднозначность не устраняется одним текстовым trailer.

Partial unique active intent освобождается только после доказанного terminal outcome; reconciliation блокирует записи затронутой ветки. Удаление staging — после permanent pins/retention и SQL result. GC pending refs/commit recipes/source reservations запрещён; при недоступности SQL/FS остановить cleanup. Приложение не выполняет автоматический `git gc --prune=now`. Гарантия — restart процесса/контейнера при сохраняемых volumes; потеря диска/несогласованное восстановление backups требует сверки, не обещания распределённой атомарности.

## 9. API-контракты

Все новые ответы/ошибки — типизированные DTO в существующем стиле; OpenAPI и генерируемые TS contracts обновляются штатным инструментом. `extra=forbid`; нельзя передать actor/repository/path/ref. Неправильная HTTP JSON-обёртка — 422 до side effect; структура model_json сохраняется по правилам 4A.

| Метод и маршрут | Запрос/результат |
| --- | --- |
| `POST /api/projects/{project_id}/tasks` | operation_id/title; 201 TaskBinding с server task UUID, M, branch_ref, head; replay тот же task |
| `POST /api/tasks/{task_id}/architecture/initialize` | Для старой task, operation_id; тот же безопасный CreateTaskBranch protocol |
| `GET /api/tasks/{task_id}/architecture` | binding: Workspace, M, observed head, published_draft_version, draft base, pending/reconciliation |
| `POST /api/tasks/{task_id}/architecture-draft/import-analysis` | Контракт §4.1; 200 immutable DraftView |
| `GET /api/tasks/{task_id}/architecture-draft/base-review?head={sha}` | Полный head→draft diff и reviewed_diff_digest по §7.1, доступная история задачи |
| `POST /api/tasks/{task_id}/architecture-draft/accept-base` | AcceptDraftBase по §7.1, новая immutable draft revision, без Git write |
| `POST /api/tasks/{task_id}/architecture/publications` | operation_id UUID, draft_version int≥1, expected_head full 40 hex SHA, reason non-empty; 200 PublishedRevision либо 202 OperationView |
| `GET /api/tasks/{task_id}/architecture/operations/{operation_id}` | stage/outcome/recovery_status, expected_head, version, diagnostic, optional exact result; foreign op 404 |
| `GET /api/tasks/{task_id}/architecture/revisions/{sha}` | immutable Domain model + metadata/digests; без working tree |
| `GET /api/tasks/{task_id}/architecture/diff?from={sha}&to={sha}` | file diff и added/changed/deleted entities с ID/полями; оба SHA в разрешённой истории |
| `GET /api/tasks/{task_id}/architecture/revisions/{sha}/artifacts/{artifact}` | artifact=A-01/A-06/A-07, один revision envelope |
| `GET /api/tasks/{task_id}/architecture/revisions/{sha}/sources/{source_id}/{part}` | part=metadata/content/parsed; pin должен присутствовать в доступной редакции; original/parse только выбранной версии, проверка Workspace |
| `GET /api/tasks/{task_id}/architecture-draft/revisions/{version}/sources/{source_id}/{part}` | То же для immutable draft; invalid/unresolved pin даёт диагностику, не latest источник |
| `GET /api/tasks/{task_id}/architecture/analyses/{run_id}/artifacts/{artifact}?cycle={n}` | Frozen initial snapshot; default cycle=0, а не latest; первоначальный draft envelope и отдельные publications по §4.1 |

Ошибки: 404 чужая область/недоступная редакция, 403 запись запрещена, 409 payload/version/head/base conflict/publication_busy/reconciliation_required, 422 структурно непубликуемый кандидат/непроверяемый pin с entity/field/code, 503 недоступность хранилища. Для durable rejection точный результат сохраняется; исправление требует новой команды с новым operation_id. Идемпотентный повтор старого успеха — 200 с тем же C даже при новом current head. Task creation использует outcome/result того же журнала с другим command_kind; completion не предполагает наличия commit.

## 10. Приёмка на настоящих Git и PostgreSQL

Это **контракт будущих тестов**, при подготовке спецификации они не запускались. Никаких in-memory Git/SQLite вместо хранилищ. HTTP тесты собирают настоящий `create_app()`/Dishka, integration SQL читается свежей сессией, fault tests перезапускают отдельный backend-процесс с теми же volumes и новым соединением к БД. Fake только на LLM-границе; Git CLI, PostgreSQL 17 и FileStorage реальные.

### 10.1. Общая воспроизводимая подготовка

Из отдельного checkout после реализации: штатный Compose с отдельным project name `pr4b-acceptance`, своими ports/volumes; не трогать окружение разработчика. `git --version` в backend image, `/data/git` writable для UID backend. Выполнить миграции, явный Workspace provisioning и создать проект W/P. Настроить local_actor на W. Получить M через API и независимо `git --git-dir=<repo> rev-parse refs/heads/main`. Сохранить артефакты проверки: HTTP request/response JSON, SQL journal dump без секретов, `git show`/refs/log.

В полном fixture: исходные байты `docs/examples/reporting-system.md`, SHA-256 `a9820f2ff6a9c67e6c9c739f05d46006c7e64a6848befcca254a152c9f280309`, 18047 байт на исследованном SHA main; все разделы BRD/данных/каталога/правил. До теста независимо проверить hash/size. Загружать через настоящий document API, получать реальные version/file/fragment UUID. Fixture mapping привязывает aliases/codes документарного эталона к этим IDs; не подставляет symbolic version за реальную запись. Скрипт не пересчитывает ожидаемый ответ из алгоритма продукта.

### 10.2. A — две задачи

1. Создать T1/T2 через API одного проекта W от одного M, пока main не меняется. Проверить `base_main_sha=M`, разные server task UUID/ref, обе ref=M; общий каталог использует те же object IDs.
2. Импортировать/создать корректный draft T1, изменить имя общего объекта, опубликовать O1 с H=M и выбранным v.
3. Получить C1!=M, единственный parent=M, task/T1=C1 через API и `rev-parse`. Ветка T2=M и main=M; их `ls-tree` и модели прежние. Повторно открыть T2 через API без фиктивной подмены actor в SQL.
4. Подменить workspace_id/repository/ref в HTTP/JSON; получить 422/ошибочный draft, убедиться, что другой repo/ref не затронут. Через revision-scoped source API T2 открыть pin на документ T1 того же Workspace; иной Workspace и source, отсутствующий в редакции, дают 404. Отдельно проверить смену main во время CreateTask: atomic verify не создаёт ветку от устаревшего M.

### 10.3. B — история модели

1. Опубликовать C1, сохранить точный ответ и model_digest. Изменить один общий объект, отношение и один view layout; опубликовать C2 от C1.
2. Открыть C1/C2 по SHA и получить API diff: точные изменённые ID/поля, сохранённые ID остальных сущностей, разные tree SHA. `git diff C1 C2 --name-status` соответствует файлам API diff.
3. Проверить provenance/typed requirement refs, Decision.status/author/basis, source version/hash/locator. Неправленные данные побайтово стабильны. C1 по-прежнему содержит прежние quality/approval, C2 содержит нужную инвалидацию, layouts других видов не меняются.
4. Перезапустить backend, повторить чтение C1. Загрузить BRD v2 и убедиться, что C1 всё ещё ссылается на v1, а не latest. Удаление pinned v1 отвергается.

### 10.4. C — A-01, A-06, A-07

1. Загрузить **весь** входной BRD fixture. На границе structured extraction подать фиксированные ответы: ровно десять принятых R-01–R-07/N-01–N-03 с заранее утверждёнными текстами и цитатами, плюс явно размеченные факты/контекст, не смешивая их с десятью требованиями. Все фрагменты документа проходят штатный pipeline; no questions/no assumptions, без реальной Qwen. Проверить run завершён, coverage complete, нет непроверенных сегментов/вопросов.
2. Явной import-analysis командой зафиксировать initial cycle=0. Сохраняются runtime requirement UUID/revision и codes, source pins, реальный результат evidence/source check анализа. Изначальный A-06 содержит выбранные факты, например `Данные о продажах`, без автоматически выдуманных сервисов. Если нужен полный ручной каталог 31/26/2 и 6 решений — отдельный явно импортируемый fixture следующей правки, а не результат первого извлечения.
3. Через API **по run_id/cycle** открыть A-01/A-06/A-07: одинаковый draft revision/model_digest, десять requirement codes, правильные UUID; есть реальный source/evidence check с result/basis/details и method, а архитектурные checks явно not_run. Опубликовать initial snapshot явным publish, получить C0; три API по C0 имеют один Git revision envelope.
4. Проследить A-06 факт → Requirement R-01 UUID/revision → source_id → file_id/version_id → fragment_id/locator/quote. Получить оригинал и parse через revision-scoped source API, независимо проверить SHA-256 и текст конкретных строк. В A-07 найти check этого pin и основания; `passed` относится к источнику, не к дизайну. Проверить соответствие selected_draft_digest исходному draft, published_model_digest — C0, а не требовать равенства двух разных кандидатов.
5. Изменить модель/требование новой редакцией, опубликовать C1. Исходные API по run_id/cycle и C0 по-прежнему открывают первоначальные A-01/A-06/A-07 и журнал анализа. Проверить A-01/A-07 связи допущения/риска отдельным fixture этапа 3 с неизменными UUID/revision; первый no-assumptions fixture не подменять им.

### 10.5. D — идемпотентность

1. После O1→C1 продвинуть task новой операцией до C2. Повторить O1 с абсолютно тем же payload: 200 и первоначальный C1, не C2; число опубликованных commits O1 — один.
2. Повторить O1 с иной reason/version/head/scope/actor: 409 `operation_payload_conflict`, исходная запись не меняется. Попытка прочесть O1 из чужой task — 404.
3. Параллельно послать одинаковый O1: один intent/commit/result, обе вкладки получают тот же итог либо 202 с тем же operation URL. Если O1 rejected, повтор возвращает ту же диагностику; исправленный intent использует новый ключ.

### 10.6. E — конкурентная публикация

1. Две вкладки читают один H и v, посылают разные operation_id с одним expected_head; отдельные HTTP соединения и SQL sessions. Test barrier удерживает первую между prepared и CAS.
2. Только одна продвигает ветку в C. Вторая получает 409 publication_busy или, после завершения первой, head_conflict; повтор второй команды после освобождения lock получает head_conflict и не публикует. Ни один losing intent не возобновляется на новом H автоматически. Main и другая task не меняются.
3. Сохранить новый draft v+1 после prepared первой операции. Первая публикует ровно v; GET draft всё ещё v+1 с содержимым второй вкладки. Попытка опубликовать устаревшую v новой операцией — draft_version_conflict. Через base-review/accept-base явно принять полный diff и получить v+2 на C; v+1 остаётся. Replay accept-base возвращает v+2; смена head/draft/review digest даёт 409. После этого публикация v+2 допускается от C.

### 10.7. F — восстановление с точками отказа

Параметризовать kill-процесс тестом на шесть обязательных точек: после SQL prepared; после создания Git commit; после создания staging ref; после CAS; непосредственно до COMMIT итогового SQL; после публикации/SQL completion до HTTP ответа. Добавить точку после freeze до записи commit, чтобы проверить planned_sha. Инъекция доступна только через test dependency, без production HTTP-флага. Использовать остановку процесса, а не только исключение внутри rollback той же SQL-сессии.

Для каждой точки: чистая task H/v, уникальный O; отправить publish, дождаться подтверждения точки тестовым каналом, завершить процесс, запустить заново с той же Git/SQL/FS, выполнить GET и повтор **того же O/payload**. Проверить:

- Ровно один опубликованный commit C с trailer O, единственный parent H; `rev-list H..task-ref --count = 1`; одинаковый C до/после повторов, `git fsck --full` без повреждений. Недостижимый подготовленный объект с тем же OID не считается вторым коммитом.
- SQL completed/result_sha=C/tree/candidate digest совпадают с Git; все pins постоянные, reservations не потеряны, staging либо очищен, либо безопасно очищается повторно.
- Содержимое C соответствует выбранной v; current draft не потерян; main/другая task неизменны; исходный author/reason/timestamp сохранён.
- SQL недоступна после CAS: нет ложного rollback/нового commit; после возвращения БД recovery дописывает результат. Повтор после потерянного HTTP возвращает исходный C.

Отдельные adversarial варианты: внешний D до CAS; D-потомок C после CAS; rewrite ветки мимо C; повреждённая staging; отсутствие Git volume; две recovery-попытки одновременно. Результат — доказанный исход либо reconciliation_required с блокировкой записи, никогда force update или выдуманный успех.

### 10.8. Дополнительные обязательные проверки

Структурная ошибка 4A (duplicate IDs/keys, missing reference/attribute, invalid JSON/unknown version) не создаёт Git ref/commit публикации, raw draft/last_valid сохраняются. Архитектурное not_run/violation допускает commit и видимо в A-07. Поддельный SHA корректного формата, другой document_id, другой fragment/version/locator, повреждённые bytes, чужой Workspace и symbolic version без mapping не проходят source verification. Миграция 1.0 не создаёт passed/approved и сохраняет исходный снимок. Цепочки инвалидации и импорт обходного confirmed/approved проверяются до publish; независимый результат и layout сохраняются.

## 11. Эксплуатационные пределы

Один локальный backend writer, PostgreSQL 17 и сохраняемые Git/file volumes уже соответствуют Compose/PDF. Потребуется установить Git CLI в Dockerfile, проверить UID/права lock/ref files, включить контролируемое recovery в существующий lifespan/health. Недоступный repo блокирует publication, но не уничтожает SQL-черновик. Readiness показывает невозможность publication/reconciliation; liveness не перезапускает приложение бесконечно из-за одной конфликтной task.

Не вводить distributed locks, Redis, брокер очередей или новый общий UnitOfWork. OS lock + SQL reservation + Git CAS решают разные задачи. Согласованное резервирование/восстановление трёх volumes требует операционной инструкции; rollback БД независимо от Git не гарантирует автоматического восстановления intent.

## 12. Решения для утверждения и оставшиеся вопросы

Предлагается утвердить:

1. PostgreSQL Workspace/Project/Task — источник области; локальный actor допущен к серверному Workspace; модель JSON не даёт полномочий.
2. Локальный bare Git на Workspace, per-ID layout, task branch от atomic verified M; main не изменяется publish.
3. Runtime 1.1 с Requirement/Rule/Check и frozen snapshots; явные миграции 1.0; документарный формат остаётся самостоятельным.
4. Полная зависимостная инвалидация команд и импорта до Git-публикации.
5. Проверка реальных immutable source versions/fragments и удержание originals/parse.
6. SQL journal, frozen commit bytes/OID до Git write, staging, CAS + retention transaction, доказательное recovery.
7. Строгая проверка current draft version при prepared; новые правки после неё сохраняются отдельно.
8. Один PR; A–F на реальных Git/PostgreSQL, детерминированный extraction fixture; никаких Qwen экспериментов/approval/merge.

Открытых технических вопросов, требующих угадывать алгоритм реализации, не оставлено. Требуется решение владельца **об утверждении предложений**, в частности расширения локального доступа с одной задачи на Workspace и включения предметных дополнений/инвалидации в 4B. Production IAM, multi-node Git, сроки удаления истории, remote providers и финальное approval остаются за границей; они не блокируют локальный вертикальный срез. Для текущей существующей БД при выполнении плана администратор должен указать серверный Workspace для backfill; подстановка из JSON запрещена.

## 13. Независимое ревью и проверки документа

Независимый read-only reviewer проверил спецификацию, затем план против специальных контрактов, PDF и 4A. Выявлены и устранены четыре существенные недоопределённости: назначение ревизий требований (registry §4/Task 4), HTTP-чтение общих pinned sources (§9/Task 7), различие selected draft и enriched publication candidate (§4.1/Task 6–7), явное принятие нового base без Git merge (§7.1/Task 7/E). Повторное ревью подтвердило закрытие всех четырёх; остаточных существенных блокеров не найдено.

Документарные проверки: Markdown — `markdownlint-cli2@0.24.2` с конфигурацией проекта; ссылки и якоря — проверка существующих целей/заголовков на закреплённом snapshot. SHA-256/размер полного BRD независимо сверены с источниками. Побайтовое сравнение с исходным архивом подтверждает отсутствие изменений всех прежних файлов. Это проверки документов; runtime A–F остаются запланированными и не объявляются пройденными.

## 14. Карта исходного кода для проверки фактов

- `backend/src/solution_architect_ai/domain/architecture/`: model, validation, operations, commands — текущая логика/неполная инвалидация.
- `backend/src/solution_architect_ai/application/services/architecture_service.py`, `application/protocols/architecture_protocols.py`, `application/models/architecture_dto.py` — сохранение/проекции 4A.
- `backend/src/solution_architect_ai/persistence/architecture/`, `persistence/models.py`, `persistence/store_context.py` — текущие версии/SQL границы/Project/Task.
- `backend/src/solution_architect_ai/di/{architecture,clarifications,documents,main}.py` — APP scope actor, task scope и workers.
- `backend/src/solution_architect_ai/domain/documents.py`, `application/services/document_service.py`, `application/services/document_identity.py`, `persistence/documents/` — originals/parse/fragment verification.
- `backend/src/solution_architect_ai/application/models/{extraction_models,clarification_models}.py` — текущие RequirementView/SourceRef/ответы/риски.
- `backend/tests/integration/test_architecture_api.py`, `backend/tests/fixtures/pr4a/` — существующая runtime-приёмка, не полный перенос документарного 1.1.

Связанный [план реализации](../plans/2026-11-29-pr4b-git-publication.md). Реализация начинается только после утверждения владельцем.
