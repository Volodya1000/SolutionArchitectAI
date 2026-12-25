# Backend: стек и границы

[Навигация](README.md) · [Предметная модель](domain-model.md) · [Persistence](persistence.md) · [Lifecycle](resource-lifecycle.md)

## Стек и направления зависимостей

Реализован модульный backend первого рабочего чата. Основные технологии и их ответственность:

- **Python 3.13** — целевая версия серверного кода.
- **uv** — зависимости, окружения и lock-файл.
- **FastAPI** — HTTP API и OpenAPI-контракты.
- **Dishka** — контейнер зависимостей и управление scope.
- **Pydantic** — валидация внешних контрактов.
- **Pydantic Settings** — загрузка конфигурации.
- **SQLAlchemy 2.x async** — работа с PostgreSQL.
- **Alembic** — миграции структуры БД.

Domain использует dataclasses/enum и чистые валидаторы без ORM/HTTP/LLM SDK. Полные DDD, CQRS, event sourcing и микросервисы MVP не нужны. Фичи группируются внутри пакетов; общие порты принадлежат их потребителю в Application.

| Пакет | Обязанность и допустимые импорты |
| --- | --- |
| domain | Архитектурные объекты, требования, решения и инварианты; стандартная библиотека и свой код |
| application | Use cases, агентные DTO и Pydantic-схемы результатов, ExtractionContextBuilder, запуск графа, порты; зависит от domain, не от адаптеров |
| persistence | SQLAlchemy, Alembic, SQL-хранилища, реализует протоколы application, может использовать domain |
| infrastructure | LangChain LLM-адаптер, композиция LangGraph и PostgreSQL checkpointer, парсеры документов, локальное файловое хранилище, PlantUML; реализует протоколы application |
| presentation | FastAPI, HTTP DTO, SSE и возможный CLI; вызывает application, не конкретные persistence/infrastructure |
| config | Чтение и валидация настроек; не импортируется domain/application |
| di | Composition root связывает реализации и lifecycle; единственная точка сборки |

**Persistence — отдельный технический пакет инфраструктурных адаптеров, а не новый внутренний архитектурный слой.** Зависимости направлены внутрь к Application/Domain. Infrastructure, Persistence и Presentation независимы друг от друга. Не вводим Domain → Persistence или универсальный `IRepository`, скрывающий различия SQL и Git.

```text
backend/src/solution_architect_ai/
  domain/
  application/
    services/             # публичные прикладные операции
    errors/
    models/{inbound,outbound}/
    protocols/{inbound,outbound}/
    internal/             # agents, prompts, context, policies, workflows, validation
  persistence/            # SQL-хранилища и миграции
  infrastructure/         # llm, resilience, concurrency, workers, parsers, storage, git
  presentation/           # routers, dependencies, HTTP errors и SSE
  config/
  di/
```

Распределение ответственности и публичная граница: [архитектура backend](backend-architecture.md).

Application DTO выражают команду/результат, а не копируют HTTP-объекты. Общие Pydantic-схемы LLM принадлежат Application, SDK-типы не выходят из Infrastructure. Mapping в domain явный; неизвестные поля внешних контрактов отклоняются.

Dishka APP scope владеет пулами/HTTP-клиентами и фабриками; REQUEST — коротким use case и SQL session. Длительный run получает отдельный execution scope и не удерживает HTTP session. APP не захватывает REQUEST. При shutdown ресурсы закрываются. Unit use cases собираются напрямую с fake-портами; integration проверяет DI/lifecycle.

## Когда вводить абстракцию

Protocol, ABC и интерфейс вводятся при конкретной пользе: несколько реальных реализаций, предусмотренная замена внешней зависимости, изоляция Application от Persistence/Infrastructure, отдельный fake для существенного тестового сценария или существенная архитектурная граница. Причина указывается рядом с контрактом. Формальный шаблон Clean Architecture, интерфейс для каждого класса, гипотетическая вторая реализация и универсальность сами по себе недостаточны. Автоматических пар `IChatService/ChatService`, `IRequirementsAgent/RequirementsAgent`, `ISettingsService/SettingsService` нет.

| Механизм | Когда уместен |
| --- | --- |
| Конкретный класс/чистая функция | Одна внутренняя реализация без значимой границы: prompt builder, чистый сервис, настройки, чистый сервис |
| `typing.Protocol` | Небольшой структурный порт, когда адаптеры и fake должны соответствовать контракту без общего наследования; соответствие проверяет type checker, runtime-проверка не заменяет тесты поведения |
| `ABC` | Нужны номинальная принадлежность, запрет создания неполной реализации через абстрактные методы или общий жизненный цикл с полезной базовой реализацией; наследование имеет реальную цель |

Protocol не автоматически лучше ABC. Форму выбираем по контракту и проверяемым свойствам. Порты чтения архитектурных ревизий, SQL UoW, immutable файлов и LLM принадлежат потребителю — Application; адаптеры находятся в `persistence` и `infrastructure`. Git, PostgreSQL и S3 имеют разные семантики: универсального `IRepository` нет. Domain не импортирует Persistence, Application не импортирует его реализации. [import-linter](quality-and-testing.md#архитектурные-импорты) сохраняет направления импортов; тесты контрактов проверяют поведение, которое lint доказать не может.

## Python 3.13 и воспроизводимость

Целевая версия — CPython **3.13** (обычная сборка с GIL). При реализации `requires-python` задаётся как `>=3.13,<3.14`, uv создаёт окружение и общий `uv.lock`; CI и контейнер устанавливают зависимости через `uv sync --locked`. Это обеспечивает одинаковое разрешение, но не заменяет фиксацию версии Python/uv и базового образа. Приложение и runtime-зависимости этим PR не создаются.

Проверено **12 ноября 2026 года**: PyPI `Requires-Python`, классификаторы 3.13 и доступность бинарных зависимостей. Снимок основных пакетов:

| Пакет | Версия | Requires-Python | Основание для Python 3.13 |
| --- | --- | --- | --- |
| FastAPI | 0.162.5 | >=3.10 | Классификатор 3.13 |
| Dishka | 1.10.1 | >=3.10 | Классификатор 3.13 |
| Pydantic | 2.14.3 | >=3.10 | Классификатор 3.13; pydantic-core разрешён для cp313 |
| Pydantic Settings | 2.16.2 | >=3.11 | Классификатор 3.13 |
| SQLAlchemy | 2.1.8 | >=3.11 | Классификатор и cp313 wheels |
| Alembic | 1.20.1 | >=3.10 | Классификатор 3.13 |
| langchain-core | 1.8.0 | >=3.11,<4 | Классификатор 3.13 |
| langchain-openai | 1.7.4 | >=3.10,<4 | Классификатор 3.13 |
| langgraph | 1.2.20 | >=3.10 | Классификатор 3.13 |
| langgraph-checkpoint-postgres | 3.2.0 | >=3.10 | Допускает 3.13 по metadata, отдельного классификатора нет; разрешение с psycopg |
| psycopg | 3.3.9 | >=3.10 | Классификатор 3.13; планируется общий PostgreSQL-драйвер SQLAlchemy/checkpointer |
| uv | 0.13.8 | >=3.8 | Поддерживает управление CPython 3.13; отдельный инструмент, не библиотека backend |

Источники: [FastAPI](https://pypi.org/pypi/fastapi/json), [Dishka](https://pypi.org/pypi/dishka/json), [Pydantic](https://pypi.org/pypi/pydantic/json), [Settings](https://pypi.org/pypi/pydantic-settings/json), [SQLAlchemy](https://pypi.org/pypi/sqlalchemy/json), [Alembic](https://pypi.org/pypi/alembic/json), [core](https://pypi.org/pypi/langchain-core/json), [OpenAI adapter](https://pypi.org/pypi/langchain-openai/json), [LangGraph](https://pypi.org/pypi/langgraph/json), [checkpointer](https://pypi.org/pypi/langgraph-checkpoint-postgres/json), [psycopg](https://pypi.org/pypi/psycopg/json), [uv](https://docs.astral.sh/uv/concepts/python-versions/).

Временный набор этих библиотек (без uv как runtime) успешно разрешён `uv pip compile --python-version 3.13 --python-platform x86_64-manylinux_2_28 --only-binary :all:`; разрешены также `psycopg[binary,pool]` для PostgreSQL. Проверка означает отсутствие конфликта metadata и наличие подходящих дистрибутивов для указанной цели. Установка и совместное выполнение backend, запросы к БД, lifecycle Dishka/checkpointer и реальные LLM этим не проверяются. Это не готовый lock приложения: версии повторно проверяются и фиксируются вместе при реализации, для целевой архитектуры контейнеров отдельно проверяются wheels/системная libpq.

Python-модель остаётся носителем предметных операций и инвариантов; JSON сериализует/восстанавливает её редакцию в Git. Проверка JSON Schema не заменяет предметные правила.


## Границы первого рабочего чата

Публичные DTO и входящие порты отделены от исходящих контрактов и `application/internal`. HTTP использует прикладные сервисы, включая простые чтения и настройки чата; сессия не удерживается во время SSE-ожидания. Текущие границы и механизм их контроля описаны в [архитектуре backend](backend-architecture.md). Чистая проверка повтора команды и конфликта находится в Domain; SQL-адаптер вызывает её под блокировкой чата в одной транзакции с созданием run/сообщений. Store использует композицию Queries.

Минимальный LLM-порт сохраняет два действия: проверку доступности модели и context-managed поток собственных Chunk. Это граница Application с LangChain/OpenAI SDK и гарантия закрытия upstream при отмене. Абстракции LangChain используются внутри одного адаптера; LM Studio, vLLM и fake не получают отдельных реализаций бизнес-логики. Модульные `logging.Logger` используют стандартную иерархию; технические события содержат IDs, модель, статус и error code, без prompt, ответа и секретов.

Контекст оценивается готовой функцией LangChain `count_tokens_approximately` через application-порт `TokenCounter`. Текст системного промпта находится в `application/internal/prompts/chat_prompts.py`, сборка сообщений — в `infrastructure/prompts.py`, адаптер счётчика — в `infrastructure/context.py`. Считаются системное сообщение и префикс ответа; выходной резерв вычитается из окна заранее. Параметр профиля `approximate_chars_per_token` по умолчанию равен 1.0 для преимущественно русскоязычных запросов; английское приближение LangChain 4 символа на токен не используется автоматически. Это оценка, которая может расходиться с токенизатором модели. Из истории выбираются целые завершённые пары и новый вопрос; незавершённые пары исключаются. Веса, tokenizer-файлы и LiteLLM ради подсчёта не добавляются.

На каждый chunk сохраняется отдельная транзакция для немедленной долговечности частичного ответа. PostgreSQL CTE заменяет четыре SQL-команды на одну, не загружая накопленный текст в Python; проверены блокировка, отмена, scope задачи и видимость первого chunk в новой транзакции. Worker читает только id/status/created_at незавершённых runs. Polling worker 100 мс и SSE 150 мс сохранён ради отзывчивости локального MVP; полные SSE-снимки обеспечивают восстановление после пропущенных событий. Брокер, уведомления и отложенное пакетное сохранение не вводятся без измеренной необходимости.

Повторами управляет `tenacity.AsyncRetrying`: число попыток ограничено обоими бюджетами, задержка использует библиотечные exponential backoff и jitter и учитывает нижнюю границу `Retry-After`. Общий deadline охватывает запросы и ожидания. Повтор допускается только для временной ошибки до сохранения первого фрагмента ответа; отмена прерывает ожидание. Повторы SDK остаются выключены. Прикладная политика находится в `application/internal/policies/generation_policy.py`, контракт исполнения — в `application/protocols/outbound/retry_protocols.py`, Tenacity-исполнитель — в `infrastructure/resilience/retry.py`.


## Изменения по ревью PR 2

Решения по именам, структуре, производительности и сохранённым гарантиям перечислены
в [чек-листе ревью](pr2-code-review-checklist.md).

### Компактные запросы для интерфейса

`GET /api/documents` возвращает активные карточки. В `latest_version` находится
последняя доступная завершённая версия или `null`, если все версии скрыты.
Подготовленные загрузки в выбор не входят. Список читается одним SQL-запросом.
`?include_archived=true` добавляет целиком архивированные карточки. Их
`archived_at` содержит дату, а `archived_version_ids` включает все версии,
недоступные для нового анализа.

Для задач используется тот же ресурс под `/api/tasks/{task_id}`.
`PUT .../documents/{file_id}/archive` и
`PUT .../documents/{file_id}/versions/{version_id}/archive` принимают
`{"archived": true}` для архива и `{"archived": false}` для восстановления.
Повтор не меняет дату. Восстановление целого документа сохраняет прежние
отдельные отметки версий. Пока документ в архиве, добавление новой версии
и изменение отметки одной версии возвращают HTTP 409. Чтение по старому
идентификатору, проверка источников и повтор уже записанной операции сохраняются.
В обзоре задачи считаются только документы с доступной версией.

`GET /api/extractions/history?limit=50&offset=0` возвращает
`{items: ExtractionSummary[], has_more: boolean}`. Размер страницы ограничен
диапазоном 1–100, смещение неотрицательно. Порядок — от новых запусков к старым,
с идентификатором запуска для разрешения одинакового времени создания.
`GET /api/extractions/{run_id}/status` возвращает такую же краткую запись:
`id`, `status`, `progress`, `error_code`, `created_at`, `model`, `version_ids`,
`analysis_scope`, `configuration_current`. SQL проецирует только метаданные;
результаты требований и покрытие не загружаются и не валидируются в этих запросах.
Полный `GET /api/extractions/{run_id}` сохраняет проверку результатов.

`GET /api/extractions/matching?version_ids=<uuid>&analysis_scope=` проверяет
точный неупорядоченный набор версий и область анализа независимо от страниц
истории. `version_ids` повторяется для каждой версии (1–20 значений),
`analysis_scope` обязателен и может быть пустым. Ответ содержит `active`,
`current_completed`, `latest_completed`: последнюю активную попытку, последний
успешный запуск с текущими профилем/контрактом/промптом и последний успешный
запуск с любой конфигурацией. Каждое поле — `ExtractionSummary | null`;
каждая категория выбирается ограниченным SQL-запросом без загрузки результатов.

`GET /api/extraction-operations/{operation_id}` восстанавливает полный запуск
по точному идентификатору команды, например после потери ответа на запуск.
Неизвестная операция или операция другой задачи возвращает 404. Все перечисленные
запросы ограничены текущей задачей.
