# Архитектура backend

[Навигация](README.md)

## Слои и направление зависимостей

```text
DI (Composition Root)
  ↓
Presentation | Infrastructure | Persistence | Config
  ↓
Application
  ↓
Domain
```

Domain содержит предметные типы и инварианты без фреймворков. Application определяет операции, политики, проверку доказательств и процессы. Persistence реализует доступ к данным; Infrastructure — LLM, файлы, Git и техническое исполнение. Адаптеры Infrastructure и Persistence не импортируют друг друга. Config читает настройки. DI собирает граф объектов и управляет временем жизни ресурсов.

## Кандидаты, проверенные значения и переходы

`ArchitectureModel` — редактируемый кандидат: ошибочные JSON и графы сохраняются
с диагностикой. `ValidatedArchitectureModel` сам проверяет граф и неизменяемость
вложенных значений. Маркер `valid` из хранилища не заменяет эту проверку.
Локальные значения revision, coverage, source range и evidence identity проверяются
без I/O; доступ, существование источника и текущий Git HEAD проверяются сценарием.
Нейтральный `token_budget.py` задаёт общий арифметический контракт Config и Application,
сохраняя независимость Config от бизнес-слоёв.

Завершённые DTO используют `ImmutableDTO`: коллекции представлены tuple,
конструктор и операции копирования валидируют весь результат. Рабочие planner DTO
сохраняют изменяемую фазу сборки. Внутренний `ProposalState` композирует основание,
генерацию и решение; mapper сохраняет прежнюю плоскую `ProposalView` и storage JSON.
Journal проверяет результат своей команды и неизменность recipe, а writer проверяет
монотонный переход под существующей блокировкой. SQL-проекции и JSON проверяются
совместно при восстановлении. Полный перечень гарантий, допустимых legacy-форм
и исключений находится в [аудите инвариантов](evidence/backend-invariants/README.md).

## Публичная граница Application

Presentation может прямо импортировать публичные деревья пакетов и нейтральную базу DTO:

- `application.services`: прикладные операции для внешнего потребителя;
- `application.models.inbound`: команды, запросы и результаты этих операций;
- `application.protocols.inbound`: входящие контракты, включая получение task-scoped сервисов;
- `application.errors`: прикладные ошибки;
- `application.models.dto`: общий Pydantic `DTO`, не зависящий от чатов.

DI имеет доступ к внутренней реализации для сборки зависимостей. Запрет прямого импорта не запрещает сервису транзитивно зависеть от внутреннего workflow.

`models.outbound` описывает обмен с внешними зависимостями: записи хранилищ, структурированные запросы/ответы, Git-рецепты и параметры исполнения. `protocols.outbound` определяет нужные приложению операции адаптеров. Входящие DTO можно переиспользовать в портах, если это тот же объект; копирование полей ради слоёв не требуется.

`internal` содержит агентов, контекст, промпты, валидацию, политики и workflows. Агентные входы/результаты и промежуточное состояние находятся здесь, а не среди HTTP DTO. Исторически публикуемые поля профиля extraction и разобранного документа остаются входящими результатами: перенос не меняет HTTP-схемы.

Внутренние `SourcePinService`, преобразование анализа и идентичность документов остаются в Application. Хэширование реализует правила неизменяемости/идемпотентности, а не само по себе инфраструктурную ответственность. Версии промптов, тексты коррекции и правила исключения производных метаданных из digest сохраняются.

## Критерий публичности и итоговый аудит

Расположение в разрешённой папке само по себе не делает компонент публичным. Публичная операция обслуживает внешний прикладной сценарий и имеет вход/выход из inbound DTO или разумно переиспользуемых domain value objects. Конструкторы Composition Root могут принимать внутренние реализации и исходящие порты; это не разрешает Presentation импортировать их через модуль сервиса. Вспомогательные методы одного сервиса закрыты; общие технические функции находятся внутри соответствующей прикладной ответственности.

Общие операции чтения черновика, статуса и доступной Git-редакции,
проверка source pins и поиск публикации находятся в `internal/architecture`.
Прикладные сервисы получают эти зависимости явно. `WorkspacePublicationService`
предоставляет создание задачи и подготовку репозитория. Служебный контекст
обсуждения находится в `internal/context`.

`WorkspacePublicationService.list_projects` — операция чтения: SQL-готовность
и проверка доступности Git commit без записи, прикладной блокировки и загрузки
полной архитектурной модели. Первичная подготовка выполняется через
`prepare_projects` при startup; создание задачи безопасно вызывает подготовку
под существующей блокировкой. Диагностика неуспешного startup хранится в сервисе
и читается GET без повторной подготовки. Прежние задачи служат свидетельством
истории: восстановление подтверждает существующие refs и SQL-готовность,
а потеря Git запрещает создание пустой истории поверх прежней.

`ActorContext` — внутренний серверный контекст субъекта из DI/persistence, а не DTO уточнения. Его `can_write` не поступает из HTTP. Extraction failure mapping находится в `internal/workflows/extraction/failure_mapping.py`; ошибки контроля evidence/context относятся к внутренним validation/context, а не к публичным исключениям. Публичные исключения операций и типизированные ошибки исходящих адаптеров сохраняются в `errors`.

`APIError`, `HealthStatus`, `DraftFailure`, `DocumentErrorView` используются исключительно HTTP-адаптером и находятся в существующем `presentation/api_models.py`. Их имена и конфигурация сериализации сохранены. Inbound модели upload/publication recovery, task bindings, extraction provenance и `StoredParse` остаются: это реальные результаты публичных операций и HTTP-схем, а не повод создавать копии DTO. Inbound protocols задают фабрики task-scoped сервисов, без технических исходящих интерфейсов.

`ParsedDocument` намеренно доступен Presentation как неизменяемый доменный value object документа с fragments/locators/table semantics. Он возвращается parsed endpoint и входит в `StoredParse`; скрывать его за полным дубликатом или формальным реэкспортом Application архитектурной пользы не даёт. Import Linter разрешает прямой доступ Presentation к Domain только через `domain.documents`; архитектурная логика не входит в эту границу. HTTP-представление ошибки при этом остаётся ответственностью Presentation.

## Общая архитектурная логика и узкие контракты

`internal/architecture/serialization.py` задаёт каноническое представление и digest.
Пакет `evidence` проверяет архитектурные ссылки, цитаты и provenance;
`applicability` отвечает за формальные правила, готовность и серверный human review.
`review` координирует preview component/data/interaction candidates.
`decisions` воспроизводит точные принятые решения, проверяет независимые добавления
и сохранение оснований при rebase. HTTP-проекции кандидатов принадлежат `proposals`.
Соседние пакеты `internal/architecture` ацикличны; shared evidence/applicability
не импортируют feature workflows. Полный module graph также проверяется на циклы.

`ArchitectureService` принимает `ArchitectureCatalogStore`, analysis service —
`ArchitectureAnalysisStore`, publication/base workflows —
`ArchitecturePublicationStore`. Полный `ArchitectureStore` остаётся у адаптеров
и Composition Root. Контекст задачи параметризован capability protocol.
`DocumentService` реализует контракты чтения parsed document, content/metadata
и workspace evidence; потребители получают нужный набор, HTTP сохраняет полный сервис.

`ArchitectureModel`, `ArchitectureObject`, `Relationship` и вложенные value types
намеренно совмещают Domain и стабильный формат HTTP/Git. `DraftView` — отдельная
прикладная оболочка с версиями и диагностикой; зеркальная копия `model` не нужна.
Полное обоснование DTO, persistence rules, протоколов и измерения до/после
находятся в [аудите границ](evidence/backend-architecture/README.md).

Проверки готовности analysis snapshot и clarification resume, дедупликация
и сборка результата extraction находятся в чистых функциях Application.
Адаптеры вызывают их внутри прежних транзакций после существующих блокировок.
Проверенное состояние не выходит за транзакционную границу перед записью.

## Генерация и исполнение

Прикладной structured-generation workflow проверяет контекст, резервирует общий бюджет, разделяет сетевые/корректирующие попытки, формирует корректирующие промпты и проверяет доказательства. Исходящие порты отделяют вызов модели, декодирование ответа, retry и техническое исполнение.

Текущие extraction и начальная генерация вопросов выбирают предложенные сервером
диапазоны источников. Application проверяет identity, редакцию, границы и текст;
каждая цитата остаётся отдельным SourceRef. Нормативный текст собирается из
полных выбранных исходных условий без свободного переписывания моделью.
Неучтённый primary-диапазон даёт типизированную schema-ошибку с сохранённым payload.
Независимый review разбирает решения составного вопроса отдельно: объём,
предпосылка, имеющийся ответ и необходимость для первоначального проектирования.
Проверка выполняется до связывания с подтверждённым конфликтом; чужая соседняя
норма не выбирается через произвольный requirement ID. Полный источник остаётся
доступен по окнам, а обязательный контекст переносит аутентичные основания.
Планировщик измеряет тот
же request/schema, который отправляется, включая историю и резерв коррекций.
При review ответа каждое окно содержит текущий вопрос и подписанное решение.
Исторические P03 и предыдущие P04 prompts/schema и прежняя проекция закреплены за точным старым
pipeline; неизвестные комбинации версий не допускаются к resume. Каналы и
состояние LangGraph checkpoint не изменены. [P04 evidence](evidence/pilot-P04/README.md)
отделяет эти технические гарантии от не пройденной семантической приёмки.

Окна extraction закрепляют непересекающиеся основные фрагменты и при наличии
бюджета добавляют по одному соседнему фрагменту той же версии документа.
Соседи помечены `context_only`: они помогают прочитать продолжение строки, но
кандидат должен ссылаться также на основной фрагмент. Покрытие учитывает только
основные фрагменты. Неизвестные ссылки сохраняются непроверенными для архитектора;
пометки контекста не скрывают ошибку модели. Проверки входного бюджета измеряют фактически отправляемые
пометки, схему и резерв коррекции; выходной бюджет оценивается по объёму исходного текста и настраиваемому
коэффициенту; это оценка планирования, а не гарантия размера результата. Исходные идентификаторы, локаторы и байты не меняются. При смене
алгоритма планирования меняются digest плана и part IDs; восстановление прежнего
незавершённого плана завершается `context_changed` до повторного использования
его результатов. Сериализуемый контракт checkpoint от этого не меняется.

Infrastructure реализует вызовы LangChain/OpenAI-compatible API, строгий JSON/Pydantic decoder, Tenacity backoff/jitter/Retry-After и asyncio timeout/cancellation. SDK не выполняет скрытых повторных запросов. Прикладная retry policy определяет допустимость повтора и доступные попытки; исполнитель не вызывает изменяющий бюджет predicate после последней попытки. Частично сохранённый чат нельзя генерировать заново.

Прикладные workflows захватывают операции, выбирают контекст, изменяют статусы, сохраняют результаты и принимают решения о восстановлении. Технические workers в Infrastructure владеют polling, TaskGroup, активными задачами, heartbeat и shutdown. Общий APP-scoped лимит capacity разделяется чатом и extraction.

Генерация заголовка повторно использует `RunStatus` и проверку переходов из
`domain/runs.py`: `queued → running → completed/failed`. Отдельного доменного
автомата для названий нет. `chats.title_generation_status = NULL` означает,
что операции генерации нет: имя задано вручную или создано для предметного
обсуждения. Ручное переименование сбрасывает операцию под блокировкой строки,
поэтому поздний результат worker не проходит условие `running`. Прежние значения
`title_state` в HTTP (`pending`, `manual` и остальные) остаются только словарём
DTO; persistence явно преобразует общий статус в это представление.

Application задаёт этапы extraction, фиксированные переходы и типизированные решения о продолжении. LangGraph хранит checkpoint, проверяет его техническую форму и переводит решения в `ainvoke`, `Command` и `interrupt`. Имена узлов и поддержка старого cycle=0 сохраняются. Разрешение resume отличается от разрешения завершить цикл: неразрешённое обязательное противоречие блокирует завершение даже после ответа на вопрос.

## Совместимость checkpoint

Старое состояние проверяется не только набором исторических полей в новом графе. Специализированный [PostgreSQL upgrade harness](checkpoint-upgrade.md) запускает отдельные процессы из двух checkout: базовый `c764ecf44bcffdb587b85058ab0587c2c09ab941` создаёт настоящие checkpoint через `AsyncPostgresSaver`, новый код продолжает те же thread/operation в той же базе без очистки. Пять сценариев проверяют частичное extraction, HITL interrupt/ответ, незавершённый обязательный конфликт, завершённый checkpoint и следующий цикл при несовпадении cycle. Детерминированная HTTP fake LLM фиксирует фактические запросы; проверяются сохранённые части, sources/evidence, вопросы, decisions, budget и повторное исполнение. Точные SHA и результаты находятся в [отчёте](checkpoint-upgrade-evidence.json). Запуск opt-in нужен при изменении checkpoint-контракта и не добавляет тяжёлый обязательный CI job.

## HTTP и DI

Файловые ответы, их OpenAPI-контракты и общая политика API описаны в
[HTTP-ответах Presentation](http-responses.md).

Роутеры находятся в `presentation/routers`; HTTP-обработчики ошибок — в Presentation. Контроллер получает прикладной сервис и адаптирует HTTP/SSE/поток файла, без прямого доступа к store или LLM. Architecture Depends разрешают сервис в task scope, сохраняя различие чтения и записи и валидацию HTTP-запроса. Application не знает FastAPI или Dishka.

DI связывает исходящие порты с адаптерами, задаёт scopes и lifecycle workers.
Провайдеры Dishka и конкретные scoped-фабрики находятся в `di/providers`;
общий `AppProvider` — в `di/providers/app.py`. Остальные модули DI разделены
по назначению:

| Модуль                            | Ответственность и основание расположения                                                                                                                            |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `di/main.py`                      | Composition Root: связывает провайдеры, HTTP-приложение и lifecycle фоновых workers.                                                                                |
| `di/server.py`, `di/container.py` | Точки запуска того же Composition Root через Uvicorn и контейнерный runtime.                                                                                        |
| `di/migrate.py`                   | Отдельная точка сборки ресурсов для Alembic и LangGraph checkpoint migrations. Сами миграции остаются в Persistence.                                                |
| `di/database.py`                  | Преобразует типизированные настройки Config в URL SQLAlchemy для провайдеров и миграций. Эта связь относится к Composition Root; Persistence не импортирует Config. |

`LLMHttpClients` описывает пару HTTP-клиентов адаптеров LLM и находится в
`infrastructure/llm/http_clients.py`. Их создание и закрытие по-прежнему
принадлежат APP-провайдеру. `SharedTaskRuntime`, `TaskContextResolver` и
scoped-фабрики остаются в `di/providers`: они связывают ресурсы и прикладные
сервисы с авторизованной задачей, делегируя проверку прав в Application.

`TaskService` проверяет право доступа и состояние задачи. `TaskContextResolver`
один раз связывает авторизованные `TaskBinding`, `ActorContext` и
`StoreContext[ArchitectureStore]` для каждой операции. Открытие короткой
транзакции происходит через `StoreContext.open()` в месте использования.
Создание задачи координирует `WorkspacePublicationService`. Восстановление
использует узкий контракт с привязкой сохранённой операции. См.
[аудит фабрик](backend-factory-refactoring.md).

## Автоматический контроль

Дополнительные контракты закрепляют границы внутри слоёв:

| Область                                                                | Ограничение                                                                                                                              |
| ---------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `di/providers`                                                         | Не зависит от `di.main`, `di.server`, `di.container`, `di.migrate` или Presentation.                                                     |
| `config`                                                               | Не зависит от Application и Domain; независимость от остальных адаптеров уже задаёт контракт слоёв.                                      |
| `application/models/inbound`, `application/errors`                     | Не зависят от services, internal, protocols и outbound DTO.                                                                              |
| Весь продуктовый backend                                               | Не зависит от `backend.tests`, `backend.test_helpers`, `pytest` и `tools`. Инструменты включены в граф как отдельный корневой пакет.     |
| Application и Domain                                                   | Помимо прежних SDK запрещены `httpx`, `openai`, `uvicorn`, `starlette`, `alembic`, `pydantic_settings`. Pydantic разрешён в Application. |
| DI, Config, Domain, Presentation, Infrastructure, inbound DTO и ошибки | `acyclic_siblings` запрещает циклы между модулями и подпакетами этих областей, включая `TYPE_CHECKING`-импорты.                          |

Глобальный запрет циклов пакетов не применяется к Application и Persistence:
там остаются взаимные зависимости групп с направленным графом отдельных
модулей, в том числе протоколы фабрик, возвращающие прикладные сервисы.
Все новые границы проверяются разрешёнными и запрещёнными синтетическими
импортами в `backend/tests/quality/test_application_public_boundary.py`.

`tools.check_resource_construction` отдельно проверяет вызовы конструкторов
SQL-ресурсов, HTTP-клиентов, пулов psycopg и Dishka-контейнеров. Для каждого
конструктора явно перечислены разрешённые модули; разрешение создания контейнера
в `di/main.py` не разрешает там создавать HTTP-клиенты. Анализ распознаёт
обычные и переименованные импорты, квалифицированные имена и generic-вызовы
вида `AsyncConnectionPool[Connection]()`. Импорты типов и аннотации допустимы.
Динамические импорты, присваивания конструкторов переменным и цепочки реэкспортов
остаются предметом ревью. Проверка входит в `tools.quality backend-static`,
а сканирование продуктового дерева также выполняется в backend-unit.

`backend/.importlinter` сохраняет контракт слоёв и запрет SDK для Domain/Application, включая Tenacity. Универсальный `AllowedImportsContract` в `tools/allowed_imports_contract.py` перебирает **все прямые рёбра** Grimp. Конфигурация задаёт несколько `source_modules`, `target_modules` и `allowed_modules`; второй независимый контракт требует только новой секции `.importlinter`, без изменения Python. Имена слоёв в реализации отсутствуют. Проверяются обязательные непустые списки литеральных имён, уникальность, существование пакетов в графе, принадлежность разрешений целям, отсутствие пересечения источников/целей и неизвестные параметры. Граница имени — точное совпадение либо точка: разрешение `models.inbound` не разрешает `models.inbound_extra`. Новый закрытый пакет запрещён по умолчанию.

```ini
[importlinter:contract:application_public_interface]
name = Presentation uses the Application public interface
type = allowed_imports
source_modules =
    solution_architect_ai.presentation
target_modules =
    solution_architect_ai.application
allowed_modules =
    solution_architect_ai.application.services
    solution_architect_ai.application.models.inbound
    solution_architect_ai.application.protocols.inbound
    solution_architect_ai.application.errors
```

Собственного анализа происхождения символов нет: `AllowedImportsContract` проверяет только прямые межмодульные рёбра Grimp. Grimp разрешает обычные aliases и относительные импорты; `TYPE_CHECKING` не исключается. Внутренние зависимости публичных сервисов и импорты DI остаются разрешёнными.

Существующий strict mypy дополнен явным `implicit_reexport = false` в `backend/pyproject.toml`. Если `chat_service` просто импортирует `ChatStore` для собственного конструктора, `from ...chat_service import ChatStore` отклоняется mypy с `[attr-defined]`; определённый там `ChatService` разрешён. Это обычная проверка экспорта Python-модуля, а не отдельное архитектурное правило. Ruff запрещает wildcard imports (`F403`), включая публичные модули.

Намеренный реэкспорт внутренних и исходящих компонентов Application через публичные пакеты запрещён правилами проекта. Запрет распространяется на `from ... import ChatStore as ChatStore`, `__all__`, `__init__.py` и передачу модулей наружу. При этом реэкспорт действительно публичного DTO допустим.

Границы автоматического контроля: allowlist не прослеживает происхождение символов и многоуровневые реэкспорты. Mypy разрешает явно объявленные экспорты, а доступ через импортированный модуль не даёт универсальной защиты архитектурной границы. Динамические конструкции (`getattr`, `importlib`, `__getattr__`, monkeypatch) также не контролируются этим контрактом. Соблюдение запрета намеренных реэкспортов проверяется на code review; автоматические проверки защищают от обычных ошибок, но не доказывают невозможность обхода. Новых инструментов и зависимостей для этого не добавлено.

Контракт запускается существующей командой `uv run --locked --project backend lint-imports backend/.importlinter`, входящей в `tools.quality backend-static`, CI и конфигурацию pre-commit. Регрессионные пробы контракта находятся в `backend/tests/quality/test_application_public_boundary.py`.

Примеры зависимостей:

```python
# Разрешено из Presentation:
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.application.models.inbound.chat_dto import StartRun

# Запрещено из Presentation:
from solution_architect_ai.application.protocols.outbound.chat_protocols import ChatStore
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent

# Разрешено из DI для сборки зависимостей:
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import SourcePinService
```

## Организация внутренних сценариев

`application/internal/architecture` сгруппирован в design, proposals, publication,
data, interactions, sources, sketches, analysis и workspace. Контекст и workflow
chat/extraction/clarifications/discussion имеют собственные пакеты. Границы —
ответственности сценариев; граф отдельных модулей остаётся ацикличным.

Чистые alias/manifest/diff/invalidation-преобразования остаются функциями.
Stateful registries владеют индексами и порядком ссылок одного контекста;
публикация и генерация используют выделенные координаторы с исходными
транзакционными и runtime-границами. Read-сервисы получают узкие протоколы;
одна инфраструктурная реализация удовлетворяет нескольким контрактам.

[Аудит, структура и доказательства совместимости](evidence/backend-refactor/README.md).
