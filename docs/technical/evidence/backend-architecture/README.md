# Архитектурные границы backend

База сравнения — актуальный `main` **17b03222c1a69abeacab62027a23f0d34add9029**,
проверенный через GitHub и `git fetch origin main` 12 декабря 2026 года.
Это merge PR #74 поверх исследованного `d382ce5`. Доменные инварианты,
`ProposalState`, неизменяемые завершённые DTO и правила переходов из #74
сохранены; они не реализовывались повторно. Снимок графа после выделения компонентов
зафиксирован на **6924eac**; отдельный коммит добавляет этот отчёт, проверки и анализаторы.

## Обнаруженные проблемы и изменения

| Проблема на актуальном main                                                 | Решение и ответственность                                                                                                        | Потребители                                                              |
| --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| Общая база `DTO` объявлена в чате                                           | `application/models/dto.py`; прежний `ConfigDict` без изменений, прямые импорты без реэкспорта                                   | Inbound/outbound DTO, внутренние модели, HTTP-only ответы                |
| Канонизация и digest находятся в `design`                                   | `architecture/serialization.py`: канонический JSON, границы записей модели, digest модели/черновика/команды                      | Design, data, interactions, proposals, publication, task persistence     |
| Ссылки, цитаты и provenance ошибочно принадлежат одному виду проектирования | `architecture/evidence`: индексы ссылок, точные цитаты, происхождение оснований                                                  | Component, data и interaction candidates                                 |
| Общая применимость зависит от publication                                   | `architecture/applicability`: формальная role policy, готовность оснований, полное серверное подтверждение каталога              | Review, proposals, все три вида кандидатов, accepted-decision proofs     |
| Preview разных видов операций находится в component design                  | `architecture/review`: диспетчер проверки, построение component preview, diff, готовность и digest review                        | Proposals и воспроизведение принятых решений                             |
| Data/interactions зависят от proposals ради HTTP-проекций                   | Проекции перенесены в `architecture/proposals`                                                                                   | Proposal HTTP-модели; вычисление кандидатов остаётся в data/interactions |
| Независимость назначений в design зависит от publication                    | `architecture/decisions`: точное воспроизведение принятия, проверка независимого добавления, сохранение доказательств при rebase | Publication и DraftBaseService                                           |
| `PublicationRuntime` связывает proposals с пакетом публикации               | `architecture/runtime.py` описывает существующий набор ресурсов исполнения                                                       | Proposal acceptance/applicability и publication; без фасада вызовов      |
| Сервисы используют полный `ArchitectureStore`                               | Специализированные capability protocols, единый SQLAlchemy-адаптер                                                               | См. таблицу ниже                                                         |
| Потребители чтения зависят от загрузки/восстановления `DocumentService`     | Узкие документные контракты; Dishka aliases возвращают ту же реализацию в том же scope                                           | См. таблицу ниже                                                         |
| Persistence выбирает готовый анализ и формирует результат извлечения        | Чистые Application rules вызываются под прежними блокировками                                                                    | `analysis_queries`, `extraction_store`, `clarification_commands`         |

Функциональное Domain остаётся самостоятельным: неизменяемые значения и чистые
функции, без ORM, HTTP, Pydantic или искусственных сущностей/иерархий.
`context` по-прежнему отвечает за сборку закреплённого контекста. `internal.models`
содержит типизированные промежуточные значения; архитектурные модели контекста,
агентных ответов и preview не зависят от реализации feature workflows.
Существующие связи extraction-моделей с `ContextPart`, валидацией языка и версиями
промптов не менялись: это используемые контракты данных, а не вызов соседнего workflow.

## Аудит публичных DTO

| Тип                                                              | Решение                                                                     | Обоснование                                                                                                                                                          |
| ---------------------------------------------------------------- | --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ParsedDocument`, fragments, locators, table/structure types     | Совместное доменное и обменное представление                                | Неизменяемое дерево документа — результат parsed endpoint и часть `StoredParse`; скрываемых полей или иной публичной структуры нет                                   |
| `ArchitectureModel`                                              | Стабильный общий формат Domain, HTTP и Git                                  | Одна и та же структура обменивается через API, сохраняется в JSON и Git-артефактах; формальный дубликат добавил бы риск расхождения форматов                         |
| `ArchitectureObject`, `Relationship`, вложенные enum/value types | Используются внутри общего архитектурного формата                           | Входы `PutObject`/`PutRelationship` уже передают эти записи, а domain validation проверяет целостность графа; дополнительного преобразования или сокрытия данных нет |
| `DraftView`                                                      | Сохранён существующий отдельный DTO                                         | Прикладная оболочка добавляет версии, автора, исходный JSON, диагностику и base head; вложенный `model` остаётся согласованным форматом `ArchitectureModel`          |
| Другие domain types в `models.inbound`                           | Сохранены устойчивые enum/value types, идентичности, диагностика и проекции | Они имеют тот же смысл и wire representation; команды уже отдельно ограничивают версии, координаты и размер ввода                                                    |
| `ActorContext`, ресурсы исполнения, agent responses              | Остаются внутренними                                                        | HTTP не получает серверные права и внутренние зависимости                                                                                                            |

Прямой импорт Presentation → Domain разрешён только для `domain.documents`.
Новая проверка отклоняет прямой доступ к архитектурным правилам даже внутри
`TYPE_CHECKING`. Общий `DTO` — явно разрешённый нейтральный модуль публичной
границы Application. Дополнительные DTO, enum, зеркальные mapper и реэкспорты
не создавались. OpenAPI до/после совпадает побайтно.

## Контракты потребителей

| Потребитель                                                        | Контракт                                                                                                       |
| ------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------- |
| `ArchitectureService`                                              | `ArchitectureCatalogStore`; дополнен чтением принятой analysis revision, которое уже использует catalog import |
| `ArchitectureAnalysisService`                                      | `ArchitectureAnalysisStore`; публикации доступны через `PublicationReader` для artifact envelope               |
| `ArchitecturePublicationService`, `DraftBaseService` и их workflow | `ArchitecturePublicationStore`: необходимые draft/registry/source-pin/publication возможности одной транзакции |
| Proposal preflight и чтение оснований                              | `ArchitectureProposalReader`                                                                                   |
| Proposal acceptance transaction                                    | `ProposalArchitectureStore`: draft write/model registry и публикационная блокировка                            |
| Draft validation                                                   | `ArchitectureModelRegistry`, только две операции над ревизиями модели                                          |
| Decision memory, history, draft reads                              | Существующие `ArchitectureCatalogReader`, `ArchitectureReadStore`, `DraftReader` сохранены                     |
| `DiscussionService`                                                | `ParsedDocumentReader`                                                                                         |
| `RequirementsExtractionService`, `BrdAddendumService`              | `DocumentVersionReader`                                                                                        |
| `ClarificationService` и clarification workflow                    | `DocumentContentReader`, metadata и проверка содержимого                                                       |
| Extraction context/finalization                                    | `DocumentReader`, объединение parsing/content/metadata без upload/recovery                                     |
| `SourcePinService`                                                 | `WorkspaceDocumentReader`, чтение версии, сохранённого parse и bytes в авторизованном workspace                |

Полный `ArchitectureStore` остаётся у Composition Root/адаптеров.
`ArchitectureTaskContext` имеет параметр типа возможностей и по умолчанию
предоставляет чтение. Фабрики используют конкретные сервисы. У `DocumentService`
сохранены реализация, HTTP-операции и время жизни; новые интерфейсы не являются
фасадами и не добавляют переходов исполнения. Прямое использование `DocumentStore`
вместо документных контрактов было бы неверным: сервис дополнительно проверяет
байты, digest и воспроизводимость parse.

## Persistence и транзакционная целостность

- `analysis_queries.read_analysis_input` по-прежнему блокирует extraction run,
  читает анализ, вопросы, историю и версии в одной сессии. Проверки завершённости,
  cycle/resume version, frozen requirements и decision timestamps теперь находятся
  в `analysis_readiness.validate_analysis_selection` и вызываются в прежней точке.
- `extraction_store.complete` сохраняет terminal/cancelling/candidates_saved guards,
  проверку статуса и количества частей после `FOR UPDATE`. `completed_extraction`
  и `merge_extraction_results` собирают результат в Application; первая точная
  запись при дедупликации, порядок требований, warnings, elapsed и finalize
  сохранены. Вставки требований и snapshot остаются атомарными.
- `clarification_commands.resume` выполняет `check_resume` после блокировки run и
  чтения актуального view. Проверки вопросов, противоречий, revision map и
  source versions остаются в транзакции перед изменением `resume_pending`.
- Обработка ответов/допущений уже использует Application transformations и Domain
  transitions из #74. Блокировки связанных extraction runs в сортированном порядке,
  revision/decision/risk locks, operation replay и повторные проверки доступа
  оставлены на месте. `clarification_queries` продолжает формировать проекцию
  через существующие чистые `requirements_with_decisions`, fingerprint и conflict rules.
- Proposal store вызывает существующие чистые правила жизненного цикла, но
  принимает решение о записи по актуальному состоянию под блокировкой. Подмена
  этого предварительной проверкой в сервисе создала бы race; она не выполнялась.
- Publication/task stores сохраняют operation journal, stage/recipe validation,
  recovery, scope/access checks, advisory/row locks и source reservations. Task
  store больше не импортирует модуль исполнения journal ради `request_digest`:
  формат идентичности команды находится в канонической сериализации.

Допустимые зависимости Persistence → Application не скрыты. Чистые проверки
состояния и формирование читаемых DTO можно вызывать из адаптера ради целостности.
Ссылки на актуальные версии extraction/clarification prompts в summary queries
сохранены: исторические snapshot должны сравниваться с точной версией pipeline.
Проверки не вынесены из транзакций; транзакционные границы и ORM queries не менялись.

## Сравнение зависимостей

Единица module edge — уникальная прямая зависимость пары локальных модулей
`solution_architect_ai`, без внешних библиотек. Package edge — уникальная пара
групп после свёртки; внутри группы рёбра не считаются. Взаимная зависимость —
неупорядоченная пара с обоими направлениями. Цикл посчитан как одна strongly
connected component; число всех возможных циклических маршрутов не используется.

| Одинаковые правила группировки                                       |    До | После |
| -------------------------------------------------------------------- | ----: | ----: |
| Все прямые module edges, runtime                                     |  2681 |  2714 |
| Все прямые module edges, включая TYPE_CHECKING                       |  2688 |  2721 |
| Прямые связи девяти исходных architecture features                   |    23 |    13 |
| Все package edges внутри architecture, включая выделенные компоненты |    23 |    42 |
| Взаимные пары architecture packages                                  |     4 |     0 |
| Циклические компоненты architecture packages                         |     1 |     0 |
| Циклические компоненты отдельных модулей, runtime / с TYPE_CHECKING  | 0 / 0 | 0 / 0 |
| Межслойные package edges, глубина 2                                  |    14 |    14 |

Четыре исходные взаимные пары: data↔design, design↔interactions,
design↔publication, proposals↔publication. Одна исходная циклическая компонента
объединяла data, design, interactions, proposals, publication, sketches, workspace.
Рост общего числа рёбер отражает явное выделение evidence/applicability/review/
decisions и контрактов чтения. Он не выдаётся за сокращение зависимостей.
В метрике исходных features исключены новые компоненты в обоих снимках;
полная метрика с их включением приведена рядом.

Полные списки рёбер: [до](before/metrics.json), [после](after/metrics.json).
Схемы тематические; стрелка Pydeps направлена от потребителя к зависимости.

| Тема                                      | До                                                                                                       | После                                                                                                  |
| ----------------------------------------- | -------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| Pydeps: candidates/evidence/applicability | [SVG](before/pydeps-candidates.svg), [PNG](before/pydeps-candidates.png)                                 | [SVG](after/pydeps-candidates.svg), [PNG](after/pydeps-candidates.png)                                 |
| Pydeps: decisions/publication             | [SVG](before/pydeps-decisions.svg), [PNG](before/pydeps-decisions.png)                                   | [SVG](after/pydeps-decisions.svg), [PNG](after/pydeps-decisions.png)                                   |
| Pyreverse: architecture capabilities      | [SVG](before/classes_architecture-capabilities.svg), [PNG](before/classes_architecture-capabilities.png) | [SVG](after/classes_architecture-capabilities.svg), [PNG](after/classes_architecture-capabilities.png) |
| Pyreverse: document consumers             | [SVG](before/classes_document-capabilities.svg), [PNG](before/classes_document-capabilities.png)         | [SVG](after/classes_document-capabilities.svg), [PNG](after/classes_document-capabilities.png)         |

## Воспроизведение

Версии: Python 3.13.9, Grimp 3.20, Pydeps 3.0.1, Pyreverse/Pylint 4.1.4,
Graphviz `dot` 2.42.4. Pydeps добавлен только в зафиксированные dev dependencies.
Один и тот же скрипт запускается для обоих checkout; настройки и списки тем общие.

```sh
uv sync --locked --project backend
git worktree add --detach ../saa-architecture-before 17b03222c1a69abeacab62027a23f0d34add9029
uv run --locked --project backend python tools/architecture_report.py \
  --repository ../saa-architecture-before --output .build/architecture-before --diagrams
uv run --locked --project backend python tools/architecture_report.py \
  --output .build/architecture-after --diagrams
```

Grimp строит отдельно runtime и полный статический граф с TYPE_CHECKING;
Import Linter проверяет полный граф. Pydeps использует bytecode/modulefinder
и не заменяет эти измерения: его темы — визуализация выбранных package edges,
`--max-bacon=0 --noise-level=10000 --max-module-depth=5 --reverse --no-config`.
Pyreverse показывает классы, наследование и типизированные ассоциации, без методов.
Dishka aliases и фабрики — runtime composition, а не дополнительные import edges;
их корректность проверяют assembled-container/API/integration сценарии.

## Сознательно сохранённые решения

Сохранены совместные Domain/API типы, функциональная модель Domain, общие
типизированные context/agent models, однонаправленная связь interactions→data,
proposals→sketches и publication→accepted-decision proofs. Сервисы-фабрики не
получили отдельных Protocol; SQLAlchemy store не разделён на адаптеры.
Не менялись схемы БД, migrations, format version, checkpoint contract, prompts,
REST/SSE endpoints, frontend или алгоритмы проверки доказательств.

## Проверки

Исполненные проверки и итог CI записываются в [verification.md](verification.md).
Новые регрессии проверяют настройки DTO, неизменённый завершённый анализ,
дедупликацию/порядок/coverage результата, прямую публичную границу и отклонение
новых feature cycles, включая TYPE_CHECKING dependencies.
