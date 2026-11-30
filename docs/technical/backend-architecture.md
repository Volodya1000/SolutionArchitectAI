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

## Генерация и исполнение

Прикладной structured-generation workflow проверяет контекст, резервирует общий бюджет, разделяет сетевые/корректирующие попытки, формирует корректирующие промпты и проверяет доказательства. Исходящие порты отделяют вызов модели, декодирование ответа, retry и техническое исполнение.

Infrastructure реализует вызовы LangChain/OpenAI-compatible API, строгий JSON/Pydantic decoder, Tenacity backoff/jitter/Retry-After и asyncio timeout/cancellation. SDK не выполняет скрытых повторных запросов. Прикладная retry policy определяет допустимость повтора и доступные попытки; исполнитель не вызывает изменяющий бюджет predicate после последней попытки. Частично сохранённый чат нельзя генерировать заново.

Прикладные workflows захватывают операции, выбирают контекст, изменяют статусы, сохраняют результаты и принимают решения о восстановлении. Технические workers в Infrastructure владеют polling, TaskGroup, активными задачами, heartbeat и shutdown. Общий APP-scoped лимит capacity разделяется чатом и extraction.

Application задаёт этапы extraction, фиксированные переходы и типизированные решения о продолжении. LangGraph хранит checkpoint, проверяет его техническую форму и переводит решения в `ainvoke`, `Command` и `interrupt`. Имена узлов и поддержка старого cycle=0 сохраняются. Разрешение resume отличается от разрешения завершить цикл: неразрешённое обязательное противоречие блокирует завершение даже после ответа на вопрос.

## HTTP и DI

Роутеры находятся в `presentation/routers`; HTTP-обработчики ошибок — в Presentation. Контроллер получает прикладной сервис и адаптирует HTTP/SSE/поток файла, без прямого доступа к store или LLM. Architecture Depends разрешают сервис в task scope, сохраняя различие чтения и записи и валидацию HTTP-запроса. Application не знает FastAPI или Dishka.

DI связывает исходящие порты с адаптерами, задаёт scopes и lifecycle workers. Прикладные решения о создании task/repository и допустимости восстановления находятся в Application; фабрика DI собирает авторизованные сервисы и не переносит SQLAlchemy в Application.

## Автоматический контроль

`backend/.importlinter` сохраняет контракт слоёв и запрет SDK для Domain/Application, включая Tenacity. Контракт `ApplicationPublicInterfaceContract` перебирает **все прямые рёбра** из Presentation в Application и проверяет четыре разрешённых префикса. Новые закрытые пакеты запрещаются автоматически. Grimp разрешает абсолютные/относительные импорты и aliases; TYPE_CHECKING не исключается.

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
