# Архитектурный рефакторинг backend

Первоначальный аудит: `main@70c6d187bb5d6f2319779d8e5e7dfc688c201932`.
В ходе работы сохранены вошедшие в main PR 67, PR 68 и PR 69; окончательная база сравнения —
`3801e23`. Их изменения контекста уточнений
сохранены; совместимый DOCX parser и проверка сохранённых parse из PR 68 также сохранены. Импорты перенаправлены в соответствующий пакет. Метрики заново
сняты для этой базы; initial baseline summary также оставлен в JSON.
Frontend, миграции, модели БД, inbound DTO, HTTP-маршруты и тексты промптов не изменены.

## Аудит до изменений

Проанализировано всё дерево `backend/src/solution_architect_ai`: исходно 490 модулей,
44 027 строк, 2 072 функции/метода, 757 классов; обновлённая база — 492 модуля,
44489 строк и 2090 функций/методов. Подсчёт включает модели и протоколы.
[Измерения](metrics.json) содержат размеры **каждого** исходного и итогового
модуля, максимальные размеры его функций и классов, McCabe complexity,
наиболее крупные функции/классы и список ограниченных внутренних API.
Размеры рассчитаны по AST; строки файлов включают импорты, комментарии и пустые строки.
McCabe рассчитан `mccabe.PathGraphingAstVisitor` из существующего dev-окружения;
булевы выражения и comprehensions отдельно не увеличивают этот показатель.
Это описание способа измерения, а не новая политика размера файлов.

Исходный граф модулей ацикличен. Порог Ruff уже ограничивал McCabe complexity
десятью; фактический максимум — 9. Функций с более чем шестью аргументами
без `self`/`cls` не было. Поэтому основная проблема — связность и владение
ответственностями, а не отсутствие линтера или формальная сложность ветвлений.

| Область | Найденная проблема | Принятое решение |
| --- | --- | --- |
| `application/internal/architecture` | 62 модуля в одном каталоге; проектирование, публикация, источники, обсуждения и чтение перемешаны | Пакеты по сценарию и фактическим импортам; существующие импорты направлены прямо в владельцев символов |
| `application/internal/context` | 28 содержательных модулей после обновления main, из которых 8 обслуживают уточнения и 7 — обсуждения/память | Отдельные контексты chat, extraction, clarifications, discussion; действительно общие actor/task/payload остаются на прежнем уровне |
| `design_validation.py` | Координация, ссылки, доказательства и три вида операций в одном модуле; повторные линейные поиски | Индексы `DesignReferenceResolver`; функции проверки компонентов, данных, взаимодействий и evidence |
| `interaction_context.py` | Несколько изменяемых коллекций передаются вместе; источники и история изменяют входной payload | Реестр ссылок и преобразования с возвращаемым результатом; модель, источники, таблицы и история разделены |
| `design_preview.py` | Создание объектов/решений, проверка назначений, готовность, diff и preconditions перемешаны | Отдельные чистые модули с единственным входом `preview` |
| `architecture_publication_service.py` | 670 строк; создание workspace, SQL prepare, Git execution и восстановление находятся в одном объекте | Фасад, `WorkspaceInitializer`, `PublicationPreparer`, `PublicationExecutor`, функция восстановления и общий журнал |
| `proposal_service.py` | Допуск, чтение, LLM execution, persistence retry, ошибки и решения пользователя в одном сервисе | `ProposalGenerationWorkflow`, `ProposalQueries`, явные acceptance/applicability dependencies |
| `domain/architecture/invalidation.py` | Граф, семантическое сравнение и восстановление статусов объединены | Функциональные модули `dependency_graph`, `semantic_comparison`, `derived_state`; прежняя точка входа |
| `validation_v11.py` | Валидатор накапливает диагностику, но одновременно знает все типы проверок; индексы subject revisions строятся многократно | Один `RuntimeValidationContext` и функции catalogue, sources, decisions, analysis; неиспользуемый `revisions` удалён |
| `design_context.py` | Выбор сущностей, aliases и manifest смешаны | Чистые `design_aliases`, `design_selection`, `design_manifest`; совместимый builder |
| `infrastructure/git/repository.py` | Планирование и проверка неизменяемого рецепта смешаны с Git I/O | Чистый `commit_recipe`; repository сохраняет команды, ref guards, публикацию и проверку доказательств |
| `persistence/architecture/store.py` | SQL резервирования источников перемешан с редакциями и import | `source_reservations`; авторизация перед делегированием и та же `AsyncSession` |
| `extraction_store.py` | Жизненный цикл анализа и кэш частей/повторная проверка находятся в одном адаптере | `ExtractionPartsStore` и общий scoped row query; транзакцией по-прежнему владеет caller |
| `clarification_queries.py` | Чтение карточки и сохранение истории редакций вопросов смешаны | SQL редакций выделен в `question_revisions`; проверки доступа и привязка к extraction остаются перед делегированием |
| `clarification_commands.py` | Журнал идемпотентности и чистые правила ответа включены в транзакционные use cases | `ClarificationOperationLog`; чистые правила в Application, остальные блокировки/переходы сохранены вместе |

Проверены также остальные модули, широкие порты, повторяющиеся аргументы,
неявные мутации и подавления линтеров. Поиск одинаковых AST-тел дал главным
образом `...` протоколов — это не дублирование бизнес-правил. Из отсутствия
статического импортера нельзя делать вывод о мёртвом коде: методы вызываются
через протоколы, Dishka и роутеры. Неподтверждённые кандидаты не удалялись.
146 функций с исключительно внутримодульным использованием на момент исходного аудита сделаны приватными;
список включён в `metrics.json`. Типы manifest и сериализуемые поля не переименованы.

## Структура до и после

```text
До:
application/internal/
  architecture/   62 модуля на одном уровне
  context/        28 содержательных модулей после обновления main
  workflows/      extraction-фазы и chat/clarification-процессы на одном уровне

После:
application/internal/
  architecture/
    design/         контекст, ссылки, проверки, компоненты, preview и diff
    proposals/      preflight, чтение, lifecycle, acceptance, applicability
    publication/    prepare, execution, recovery, journal и доказательства
    data/           данные, потоки, их контекст, проверки и проекции
    interactions/   интерфейсы/вызовы, контекст, проверки и проекции
    sources/        закреплённые источники и их проверка
    sketches/       источники и контекст эскизов
    analysis/       преобразование принятого анализа
    workspace/      чтение редакций, черновики, каталог и память решений
  context/
    chat/ extraction/ clarifications/ discussion/
    actor_context.py architecture_task_context.py ...
  workflows/
    chat/ clarifications/ extraction/ proposals/
    generation_runtime.py structured_output_generator.py transactions.py ...
domain/architecture/
  dependency_graph.py semantic_comparison.py derived_state.py invalidation.py
  runtime_validation/{context,catalogue,sources,decisions,analysis}.py
  validation_v11.py
```

Категории не объявлены независимыми пакетами: например, data/interactions
пользуются механизмами design, а design координирует их проверки. Запрещены
циклы **модулей**, а не необходимое сотрудничество сценариев. Новый тест строит
Grimp-граф всего backend, включая `TYPE_CHECKING`, и проверяет топологическую сортировку.
Прежние 11 import-linter contracts продолжают проверять границы слоёв.
Нет переходных forwarding-модулей, wildcard exports или `utils/helpers/common`.

`publication_identity` и `publication_lookup` объединены в `publication_journal`:
они обслуживают одну идентичность операции и её durable lookup/save.
Зависимостный DTO `ProposalReviewServices` удалён. Небольшие `design_profile`,
`source_models`, codec protocol и runtime-конфигурации оставлены: они имеют
самостоятельных потребителей и не требуют собственного жизненного цикла.

## Функции, объекты и протоколы

- `DesignReferenceResolver` владеет индексами одного неизменяемого контекста.
  `setdefault` сохраняет первый элемент при некорректных дубликатах, как прежний
  `next`; отсутствие relationship сохраняет `StopIteration`, а object — прежние
  field-specific diagnostics. Индексы создаются один раз на валидацию.
- `OperationReferenceRegistry` владеет local keys и обновляемыми existing refs
  одного предложения. Устранено одинаковое правило идентичности data/interaction
  операций. Проверка `clear_fields` остаётся чистой и сохраняет прежний порядок.
- `SourceReferenceRegistry` владеет совместно изменяемыми identities/records
  одного prompt. Документы и locations используют разные экземпляры с `P`/`LOC`.
  Canonical JSON, первое появление, номера и порядок записей сохранены.
  `prompt_sources`, `prompt_tables`, `prompt_history` возвращают новые структуры;
  новые тесты проверяют сохранность входа, а не тексты инструкций модели.
- Publication-компоненты — imperative shell с реальными I/O-зависимостями.
  Они не наследуют фасад и не обращаются к его внутренним полям. На публичной
  границе фасад сохраняет авторизацию и command-runner admission. Эфемерные
  координаторы получают актуальный task binding; их конструкторы не открывают
  SQL-сессии и не захватывают lock. `PublicationRuntime` остаётся общим runtime,
  созданным Composition Root. Исходные Dishka scopes не изменены.
- `ProposalGenerationWorkflow` владеет допуском фоновой генерации, бюджетом,
  timeout/cancellation, LLM capacity, preview, сохранением и terminal failure.
  `ProposalQueries` обслуживает чтение, верификацию и актуальность карточек.
  Проверки сохранённой базы теперь принадлежат `ProposalPreflight` и повторно
  используются обоими потребителями. `ProposalRuntime` оставлен: это реально
  используемые параметры исполнения и APP-scoped ресурсы workflow, а не facade
  двух разных review-сервисов. Acceptance и applicability внедряются отдельно.
- `RuntimeValidationContext` содержит модель, revision indexes и diagnostic sink.
  Функции проверки получают этот контекст явно и выполняются в исходном порядке.
  Для invalidation, alias/manifest и diff дополнительные классы не понадобились.
- `ArchitectureStore` и `ArchitectureRepository` остаются составными контрактами
  полного адаптера. Отдельно определены draft read/write, catalog read/write,
  analysis import, revision registry, source pins, Git revision read, draft diff/ref
  guard, commit planning и publication. `PublicationReader` отделён от команд.
  `ArchitectureHistoryService` принимает read-only store/task и Git reader;
  `DecisionMemoryService` — catalog reader. Структурная взаимозаменяемость
  проверяется strict Mypy на реальных адаптерах и DI-фабриках; отдельные
  реализации для каждого протокола не создавались.

Strategy для трёх ветвей scope не вводится: отличаются typed response schemas,
формат модели и обработка overflow взаимодействий, а не только имя алгоритма.
Текущие короткие типизированные ветви проще общего registry с приведениями типов.
Полноценная plugin-расширяемость сейчас не требуется (YAGNI).

## Транзакции и совместимость

Сохранены repository → workspace → draft lock order, SQL `open()` boundaries,
source reservation до freeze, фиксация pins вместе с результатом, Git expected HEAD,
замороженный рецепт, staging/retention refs, CAS, operation journal, cleanup и replay.
События fault injection остаются на тех же шагах и внутри тех же транзакций.
Recovery вызывает те же state transitions и проверяет те же доказательства.
Извлечённые persistence-компоненты используют исходную сессию; они не делают commit.

[Fixtures](../../../../backend/tests/fixtures/backend_refactor/design.json) получены
исполнением **исходного** кода базы, а не новой реализацией. Они фиксируют модель
в исходном порядке, canonical storage, manifest, input digest, response, prompt,
preview, полную карточку и applicability revision digest для всех трёх scopes.
Тесты сравнивают строки побайтово, включая идентификаторы, порядок, diff и preconditions.
OpenAPI до/после совпадает побайтово; SHA-256:
`0f37526f48ad0b97327fd179f27e5bc08540e6d1ea121a5746e9be9d4f00bb84`.

## Размеры и сложность

| Исходный компонент | До, строк | Итоговая точка входа, строк | Куда выделена работа |
| --- | ---: | ---: | --- |
| ArchitecturePublicationService module | 670 | 185 | workspace initializer, preparer, executor, recovery, journal |
| ProposalService module | 505 | 146 | generation workflow (344), queries, preflight |
| design_validation | 490 | 93 | references, evidence, component/data/interaction validation |
| interaction_context | 473 | 123 | model, source registry, tables, history |
| design_preview | 545 | 125 | component candidate, assignment review, checked proposal, candidate diff |
| design_context | 362 | 103 | aliases, selection, manifest |
| invalidation | 533 | 34 | dependency graph, semantic comparison, derived state |
| validation_v11 | 536 | 25 | runtime context и пять групп проверок |
| git/repository | 552 | 421 | commit recipe |
| architecture/store | 461 | 410 | source reservations |
| extraction_store | 625 | 528 | scoped row query и parts cache |
| clarification_commands | 495 | 430 | operation log и чистые answer rules |
| clarification_queries | 486 | 407 | question revisions |

Уменьшение точек входа не равно уменьшению всего кода: итог — 547 модулей,
45743 строк, 2130 функций/методов и 779 классов. Рост связан с явными импортами,
узкими протоколами и фасадными делегированиями; это стоимость разделения границ.
Максимальный файл уменьшился с 670 до 528 строк; максимальная функция осталась
100 строк (как на обновлённой main), McCabe — 9, функций с более чем шестью аргументами и циклов — 0.
Сложность отдельных бизнес-правил не объявляется уменьшенной только из-за переноса.

## Проверки

Исходная база:

- `python -m tools.quality backend-static`: passed, 11 contracts kept;
- `python -m tools.quality backend-unit --coverage`: 1 404 passed, 1 skipped;
- `python -m tools.quality backend-integration --coverage`: 659 passed;
- combined line/branch coverage: 93.64% (statements 95.93%, branches 81.59%).

После рефакторинга:

- до обновления main unit/adapter-набор: 1 414 passed, 1 skipped;
- после объединения main GitHub Actions backend-unit: 1 446 passed, 1 skipped;
- focused compatibility/reference/registry/graph checks: passed;
- OpenAPI: byte-identical;
- окончательный путь fault injection генерации проверен повторным набором из 40 integration-тестов: passed;
- актуальные результаты полного integration-набора,
  combined coverage и CI публикуются в [PR 70](https://github.com/Volodya1000/SolutionArchitectAI/pull/70).

В полном integration-наборе есть SQL transaction boundaries, конкурентные запросы,
повторная публикация, source reservation/pins, cancellation, process kill/restart,
восстановление частичных сбоев и доступ к чужой задаче. Эти тесты сохранены и
выполняются на PostgreSQL, Git и FileStorage; двойники SQLAlchemy не добавлялись.
LLM API не вызывается: окружение обычных проверок очищается от `SAA_*`, работает fake LLM.

## Оставшиеся вопросы

- `StructureValidator`, extraction lifecycle и транзакционные clarification use cases
  остаются сравнительно крупными. Их взаимосвязанные переходы и lock order не
  дробятся ради численного лимита; после текущего выделения кеша, журнала и pure
  rules оставшиеся обязанности читаются вместе.
- `ArchitectureStore` остаётся необходим полным command workflows; сужены реальные
  read-потребители. Дальнейшее сужение каждого параметра оправдано при появлении
  отдельного потребителя, а не для создания неиспользуемых интерфейсов.
- Scope branches намеренно остаются явными. Новых архитектурных фреймворков,
  плагинных фабрик и стратегий с одним потребителем нет.
