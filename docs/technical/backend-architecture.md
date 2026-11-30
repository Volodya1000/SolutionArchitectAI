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

## Публичная граница Application

Presentation может прямо импортировать только четыре дерева пакетов:

- `application.services`: прикладные операции для внешнего потребителя;
- `application.models.inbound`: команды, запросы и результаты этих операций;
- `application.protocols.inbound`: входящие контракты, включая получение task-scoped сервисов;
- `application.errors`: прикладные ошибки.

DI имеет доступ к внутренней реализации для сборки зависимостей. Запрет прямого импорта не запрещает сервису транзитивно зависеть от внутреннего workflow.

`models.outbound` описывает обмен с внешними зависимостями: записи хранилищ, структурированные запросы/ответы, Git-рецепты и параметры исполнения. `protocols.outbound` определяет нужные приложению операции адаптеров. Входящие DTO можно переиспользовать в портах, если это тот же объект; копирование полей ради слоёв не требуется.

`internal` содержит агентов, контекст, промпты, валидацию, политики и workflows. Агентные входы/результаты и промежуточное состояние находятся здесь, а не среди HTTP DTO. Исторически публикуемые поля профиля extraction и разобранного документа остаются входящими результатами: перенос не меняет HTTP-схемы.

Внутренние `SourcePinService`, преобразование анализа и идентичность документов остаются в Application. Хэширование реализует правила неизменяемости/идемпотентности, а не само по себе инфраструктурную ответственность. Версии промптов, тексты коррекции и правила исключения производных метаданных из digest сохраняются.

## Критерий публичности и итоговый аудит

Расположение в разрешённой папке само по себе не делает компонент публичным. Публичная операция обслуживает внешний прикладной сценарий и имеет вход/выход из inbound DTO или разумно переиспользуемых domain value objects. Конструкторы Composition Root могут принимать внутренние реализации и исходящие порты; это не разрешает Presentation импортировать их через модуль сервиса. Вспомогательные методы одного сервиса закрыты; общие технические функции находятся внутри соответствующей прикладной ответственности.

Итоговая проверка потребителей убрала `WorkspacePublicationService` из `services`: только DI вызывает подготовку task/repository и перечисление незавершённых публикаций, теперь это `internal/architecture`. Git lock, авторизация, идемпотентность, восстановление и workspace/repository scope сохранены. Там же находятся shared draft mapping/validation, проверка доступа к ревизии и поиск publication operation. Служебный контекст discussion находится в `internal/context`.

`ActorContext` — внутренний серверный контекст субъекта из DI/persistence, а не DTO уточнения. Его `can_write` не поступает из HTTP. Extraction failure mapping находится в `internal/workflows/extraction/failure_mapping.py`; ошибки контроля evidence/context относятся к внутренним validation/context, а не к публичным исключениям. Публичные исключения операций и типизированные ошибки исходящих адаптеров сохраняются в `errors`.

`APIError`, `HealthStatus`, `DraftFailure`, `DocumentErrorView` используются исключительно HTTP-адаптером и находятся в существующем `presentation/api_models.py`. Их имена и конфигурация сериализации сохранены. Inbound модели upload/publication recovery, task bindings, extraction provenance и `StoredParse` остаются: это реальные результаты публичных операций и HTTP-схем, а не повод создавать копии DTO. Inbound protocols задают фабрики task-scoped сервисов, без технических исходящих интерфейсов.

`ParsedDocument` намеренно доступен Presentation как неизменяемый доменный value object документа с fragments/locators/table semantics. Он возвращается parsed endpoint и входит в `StoredParse`; скрывать его за полным дубликатом или формальным реэкспортом Application архитектурной пользы не даёт. Зависимость Presentation → Domain соответствует направлению слоёв. HTTP-представление ошибки при этом остаётся ответственностью Presentation.

## Генерация и исполнение

Прикладной structured-generation workflow проверяет контекст, резервирует общий бюджет, разделяет сетевые/корректирующие попытки, формирует корректирующие промпты и проверяет доказательства. Исходящие порты отделяют вызов модели, декодирование ответа, retry и техническое исполнение.

Infrastructure реализует вызовы LangChain/OpenAI-compatible API, строгий JSON/Pydantic decoder, Tenacity backoff/jitter/Retry-After и asyncio timeout/cancellation. SDK не выполняет скрытых повторных запросов. Прикладная retry policy определяет допустимость повтора и доступные попытки; исполнитель не вызывает изменяющий бюджет predicate после последней попытки. Частично сохранённый чат нельзя генерировать заново.

Прикладные workflows захватывают операции, выбирают контекст, изменяют статусы, сохраняют результаты и принимают решения о восстановлении. Технические workers в Infrastructure владеют polling, TaskGroup, активными задачами, heartbeat и shutdown. Общий APP-scoped лимит capacity разделяется чатом и extraction.

Application задаёт этапы extraction, фиксированные переходы и типизированные решения о продолжении. LangGraph хранит checkpoint, проверяет его техническую форму и переводит решения в `ainvoke`, `Command` и `interrupt`. Имена узлов и поддержка старого cycle=0 сохраняются. Разрешение resume отличается от разрешения завершить цикл: неразрешённое обязательное противоречие блокирует завершение даже после ответа на вопрос.

## Совместимость checkpoint

Старое состояние проверяется не только набором исторических полей в новом графе. Специализированный [PostgreSQL upgrade harness](checkpoint-upgrade.md) запускает отдельные процессы из двух checkout: базовый `c764ecf44bcffdb587b85058ab0587c2c09ab941` создаёт настоящие checkpoint через `AsyncPostgresSaver`, новый код продолжает те же thread/operation в той же базе без очистки. Пять сценариев проверяют частичное extraction, HITL interrupt/ответ, незавершённый обязательный конфликт, завершённый checkpoint и следующий цикл при несовпадении cycle. Детерминированная HTTP fake LLM фиксирует фактические запросы; проверяются сохранённые части, sources/evidence, вопросы, decisions, budget и повторное исполнение. Точные SHA и результаты находятся в [отчёте](checkpoint-upgrade-evidence.json). Запуск opt-in нужен при изменении checkpoint-контракта и не добавляет тяжёлый обязательный CI job.

## HTTP и DI

Роутеры находятся в `presentation/routers`; HTTP-обработчики ошибок — в Presentation. Контроллер получает прикладной сервис и адаптирует HTTP/SSE/поток файла, без прямого доступа к store или LLM. Architecture Depends разрешают сервис в task scope, сохраняя различие чтения и записи и валидацию HTTP-запроса. Application не знает FastAPI или Dishka.

DI связывает исходящие порты с адаптерами, задаёт scopes и lifecycle workers. Прикладные решения о создании task/repository и допустимости восстановления находятся в Application; фабрика DI собирает авторизованные сервисы и не переносит SQLAlchemy в Application.

## Автоматический контроль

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

Дополнительный AST-анализ `tools/import_origins.py` читает исходники без импорта прикладных модулей. Он разрешает импортированные имена и пути атрибутов модулей, aliases, относительные импорты, `__init__.py`, несколько уровней реэкспорта и `TYPE_CHECKING`. Объединяются возможные bindings веток `if`; глобальные имена функций проверяются с учётом последующих импортов, методы не наследуют namespace класса. Проверка запрещает импорт `ChatStore` через публичный `chat_service`, но разрешает определённый там `ChatService`, даже когда его конструктор зависит от `ChatStore`. Реэкспорт публичного DTO из другого разрешённого пакета допустим. Wildcard import через проверяемую границу запрещён; wildcard в цепочке реэкспорта не скрывает закрытое происхождение.

Это ограниченный статический анализ импортов, а не выполнение Python и не доказательство невозможности намеренного обхода. Он не моделирует произвольное получение атрибутов через `getattr`, `importlib`, `exec`, `__getattr__`, monkeypatch, произвольные фабрики/возвращаемые объекты, полную межпроцедурную передачу значений и все динамические изменения областей видимости. Условные экспорты могут рассматриваться консервативно. Внешние squashed-узлы Grimp остаются непрозрачными; исходники SDK не превращаются в публичный API приложения. Обычные зависимости реализации сервиса не обходятся транзитивно и не запрещаются.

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
from solution_architect_ai.application.internal.architecture.source_pin_service import SourcePinService
```
