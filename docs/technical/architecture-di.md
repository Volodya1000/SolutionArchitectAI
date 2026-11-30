# Зависимости API черновика и анализа

Рефакторинг PR #24 сохраняет прикладные операции и HTTP-контракты восьми
эндпоинтов черновика и принятого анализа. URL, тела, ответы, права,
транзакции и ошибки не изменяются.

## Разрешение зависимостей

`presentation/dependencies/architecture.py` предоставляет готовые сервисы.
Dishka внедряет фабрики через `FromDishka` и `@inject`, FastAPI валидирует
аргументы зависимости до выполнения её тела.

Чтение текущего и последнего корректного черновика использует
`ReadArchitecture`: зависимость ожидает `factory.for_task(task_id)`,
эндпоинт вызывает `await service.get()`.

Для остальных операций зависимость объединяет все входные параметры
операции и разрешение сервиса. Например, `write_draft_edit(task_id, body,
factory)` возвращает `AuthorizedCommand[ArchitectureService, EditDraft]`.
Эндпоинт `edit_draft(request: WriteDraftEdit)` выполняет
`await request.service.edit(request.body)`. Один общий frozen dataclass
используется для трёх команд; revision, projection и artifact имеют простые
типизированные структуры со своими path/query аргументами.

Все параметры операции объявлены только в разрешающей зависимости.
Поэтому невалидные body/path/query завершаются HTTP 422 до вызова фабрики
и авторизации, в том числе для отсутствующей задачи, read-only доступа
и reconciliation. Нет повторной валидации параметров в эндпоинте.
Порядок отдельных ошибок внутри массива detail определяется FastAPI;
их поля, ограничения и HTTP-коды сохранены.

Обычный отдельный eager Depends для операций с дополнительным вводом
мог бы авторизовать раньше его валидации и вернуть 404/403/409 вместо 422.
Структура запроса сохраняет приоритет штатными средствами FastAPI:
не нужны Awaitable, closing, lazy proxy, динамические сигнатуры или
собственный DI. Кеш Depends содержит готовый переиспользуемый сервис.

## Контекст и прикладной слой

Неизменяемый `ArchitectureTaskContext` остаётся в composition-слое `di`.
Он объединяет авторизованный `TaskBinding`, локальный `ActorContext` задачи
и `StoreContext[ArchitectureStore]`. Оба метода фабрики получают контекст
через `_create_task_context()`. Фабрика stateless в `Scope.APP`, контекст
и сервис принадлежат конкретному разрешению зависимости.

`ArchitectureAnalysisService` получает store context, codec, actor,
repository scope и source pin service явно. Зависимость от экземпляра
`ArchitectureService` удалена. Общие функции `ensure_can_write(actor)` и
`draft_view(revision, codec)` находятся в существующем модуле
`architecture_service`; классы, протоколы и дополнительные фабрики
для двух функций не вводятся. Метод `ArchitectureService.view()`
делегирует общее преобразование для существующих history/base вызовов.

Операции обоих сервисов используют `actor.task_id`. Удалено только
сравнение этого ID с самим собой. Сохранены проверка `can_write`,
`TaskService.authorize()` в фабрике, Workspace/Repository isolation,
проверки persistence и reconciliation. Границы `StoreContext.open()`
не изменены. Конструкторы history/base отклоняют несовместимые
идентификаторы задач и Workspace; base также проверяет repository scope
history относительно publication. Это сохраняет защиту, которую раньше
обеспечивала передача task ID в draft-операции.

## Проверки и границы

Лёгкие HTTP-тесты используют собранный `create_app()`, настоящий
FastAPI/Dishka и простую фабрику на внешней границе. Они проверяют
валидацию до авторизации, точные поля ошибок без дублей, read/write режим
и один вызов фабрики для валидного ввода всех восьми операций.
Отдельный небольшой FastAPI-тест проверяет готовый сервис в кеше Depends.
Unit-тесты проверяют отклонение несовместимых history/base контекстов.

Прежние PostgreSQL-тесты переиспользуются для успешных операций,
параллельных задач, read-only/reconciliation и Workspace/Repository.
Запуск с `-W error::RuntimeWarning` проверяет отсутствие незакрытых coroutine.
Штатные `tools.quality fast/full` проверяют типизацию, импорты,
безопасность, persistence, HTTP, frontend и runtime. `api:check` проверяет
совпадение OpenAPI/TypeScript/Zod с автономной backend-схемой.

Одиннадцать ручных разрешений в `architecture_publication_routes.py`,
повторные разрешения вложенных history/base сервисов и Git publication
остаются за границей этой доработки. Миграции и обновления зависимостей
не требуются; используются закреплённые FastAPI 0.165.0 и Dishka 1.10.1.
