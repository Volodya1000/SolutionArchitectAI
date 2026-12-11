# HTTP-ответы Presentation

[Архитектура backend](backend-architecture.md) · [Проверки](quality-and-testing.md)

## Результат аудита

Проверены все модули `presentation`, регистрация приложения и `frontend/nginx.conf`.

| Область | Обнаруженная проблема | Решение |
| --- | --- | --- |
| `diagrams`, `sketches` | Дублируются выбор SVG/PlantUML, MIME, имена, CSP и кеширование; файлы эскизов не описаны в OpenAPI | Общая `diagram_response`, единый файловый контракт |
| HTML-экспорт каталога данных | Ещё одна сборка файлового Response; отсутствует OpenAPI MIME | Общая `file_response` и binary-контракт text/html |
| `document` | Отдельная сборка download/ETag; Unicode без ASCII fallback; нет Cache-Control | `document_response` с безопасным именем и хэшем отправленных байтов |
| `architecture_publication` | Источники выдаются без nosniff, CSP, ETag и запрета кеширования; бинарное содержимое описано только как JSON | Тот же документный ответ; бинарные MIME дополняют существующий JSON-контракт |
| `proposals`, JSON эскизов | Семь ручных установок Cache-Control, разные значения и неполное покрытие эндпоинтов | Общая политика всего API |
| `chat` | SSE `no-cache` разрешает хранение с последующей перепроверкой | `private, no-store`, сохранён `X-Accel-Buffering: no` |
| Остальные роутеры, ошибки и валидация | JSON содержит корпоративные данные, но явная политика кеширования отсутствует | Общая политика применяется к ошибкам, включая неожиданные 500 и 422 |
| Nginx | Дублирование nosniff, HTML-ошибки proxy и idle timeout 180s при более длинном бюджете backend | Единственный nosniff; JSON и no-store для API-ошибок proxy; настраиваемый timeout 3660s |

Добавленный в актуальную `main` HTML-экспорт каталога данных использует ту же
`file_response`; его существующие CSP, кеширование, имя и содержимое сохранены.

`GitArtifactView`, исторические файлы ревизии, parsed-документы и `ModelView`
остаются существующими JSON-представлениями. Аудит не меняет их бизнес-контракт.
Обработчики ошибок сохраняют статусы и JSON. DI и проверка доступа не изменены.

## Итоговая структура

- `presentation/file_responses.py`: функции файлового транспорта, MIME,
  Content-Disposition, CSP, необязательный ETag и соответствующая OpenAPI-схема.
  `file_response` подходит и для других артефактов; `document_response` и
  `diagram_response` задают конкретные правила без DI и дополнительных интерфейсов.
- `presentation/response_policy.py`: ASGI middleware для двух общих заголовков
  всего `/api/`: Cache-Control и nosniff. Тело не читается и не буферизуется.
  `HttpApp` оборачивает весь стек, включая ServerErrorMiddleware, чтобы защитить
  и неожиданные 500. Здесь нет CSP или Content-Disposition, зависящих от представления.
- `presentation/openapi.py`: документирует общие API-заголовки в каждом ответе,
  включая ошибки. Файловые контракты добавляют MIME, binary и файловые заголовки.
- Роутеры вызывают сервис и выбирают функцию ответа. HTTP-зависимости не
  добавляются в Application, Domain, Infrastructure или Persistence.

## Политики заголовков

Во всех строках API `Cache-Control: private, no-store` и
`X-Content-Type-Options: nosniff`. `no-store` запрещает сохранение как общим,
так и браузерным HTTP-кешем; `private` явно фиксирует конфиденциальность.

| Ответ | MIME | Content-Disposition | CSP | ETag / дополнительные заголовки |
| --- | --- | --- | --- | --- |
| JSON, изменяемые ресурсы, ошибки | `application/json` | Нет | Нет | Нет |
| Ошибки самого Nginx для API | `application/json`, исходный HTTP-статус, `{"code":"..."}` | Нет | Нет | Нет |
| Неизменяемые версионные данные в JSON | `application/json` | Нет | Нет | Нет |
| SVG вида или эскиза | `image/svg+xml` | По умолчанию inline; `download=true` — attachment | `default-src 'none'; style-src 'unsafe-inline'; sandbox` | Нет |
| PlantUML | `text/plain; charset=utf-8` | По умолчанию inline; `download=true` — attachment | `default-src 'none'; sandbox` | Нет |
| Исходный документ, включая источник Git/черновика | Разрешённый документный MIME; неизвестный — `application/octet-stream` | attachment | `default-src 'none'; sandbox` | Quoted SHA-256 отправленных байтов |
| HTML-экспорт каталога данных | `text/html; charset=utf-8` | attachment | `default-src 'none'; sandbox` | Нет |
| Другой файловый артефакт | Явно заданный валидный MIME; по умолчанию `application/octet-stream` | По умолчанию attachment | `default-src 'none'; sandbox`; SVG допускает inline styles | SHA-256 по явному запросу вызывающего кода |
| SSE | `text/event-stream; charset=utf-8` | Нет | Нет | `X-Accel-Buffering: no` |
| Статика frontend | По расширению Nginx | Без изменений | Без изменений | Существующая политика кеша; nosniff от Nginx |

### Обоснование кеширования

JSON и изменяемые ресурсы не должны возвращаться из HTTP-кеша после изменений
модели или прав. Версионные SVG, PlantUML и документы тоже конфиденциальны:
неизменяемость содержимого не разрешает его хранение в HTTP-кеше. Поэтому здесь
нет `public`, `max-age` или `immutable`. Браузерная загрузка с диска и прикладной
React Query cache имеют отдельный жизненный цикл; no-store ими не управляет.

Документный ETag сохранён для совместимости и идентичности представления,
а не для включения кеша. Новый расчёт по фактическим байтам также распространяется
на исторические источники. Условный GET не добавлен: запрос с If-None-Match
снова проверяет доступ и получает обычный 200 с no-store. У SVG/PlantUML
ранее не было ETag, добавлять валидатор без сценария использования не требуется.
SSE больше не разрешает хранение потока; формат событий, heartbeat и отключение
proxy buffering сохранены. Nginx по-прежнему имеет `proxy_cache off`.

### Безопасность файлов и прямого открытия URL

Имена содержат ASCII `filename` и UTF-8 `filename*` по RFC 8187. Удаляются
компоненты пути POSIX/Windows, управляющие символы и bidi overrides; опасные
символы заменяются. Unicode нормализуется в NFC и percent-encode использует
`safe=''`. CR/LF, кавычки, NUL и метаданные MIME не могут создать новый заголовок.
Неизвестный MIME исходного документа выдаётся как бинарный attachment.

Существующий allowlist sanitizer SVG в Infrastructure не изменён: он удаляет
script, foreignObject, обработчики событий, ссылки и внешние ресурсы. Файловый
ответ получает уже проверенный SVG. Независимый CSP sandbox запрещает скрипты
и доступ к origin, а default-src запрещает загрузку ресурсов даже при прямом
открытии URL. Inline styles нужны существующим безопасным стилям рендера.
Для других файлов они не разрешаются. Attachment документов дополнен sandbox
на случай отображения браузером; nosniff предотвращает переинтерпретацию MIME.
JSON и SSE не получают файловый CSP или Content-Disposition.

Nginx скрывает upstream nosniff и устанавливает один собственный заголовок.
Так защита сохраняется для статики и ошибок самого proxy, а дублирования
HTTP-заголовка нет. Backend задаёт тот же заголовок для прямого обращения к API.
Referrer-Policy остаётся общей политикой Nginx без изменений.

### Ошибки proxy и длительные операции

Server-level `error_page` работает и для ошибок до выбора location, например
некорректного Content-Length. `map` классифицирует нормализованный `$uri` по
границе `/api`; query и percent-encoded пути не меняют политику. Named handlers
сохраняют URI и исходный HTTP-статус. JSON содержит только фиксированный code,
без отражения URI, заголовков или внутренних сообщений Nginx. Для остальных
запросов сохраняется HTML-тип ошибки.
В error handlers `types { }` исключает выбор MIME по расширению исходного URI:
ошибка API для пути `.svg`/`.html` остаётся JSON, ошибка frontend для `.css` — HTML.

`proxy_intercept_errors off` не позволяет заменять прикладные ошибки FastAPI.
Server-level Cache-Control добавляется только к API-ответам без upstream
Cache-Control: собственные ошибки proxy защищены, дублирования заголовка нет.
Все обработчики наследуют nosniff и Referrer-Policy. CSP и Content-Disposition
для JSON-ошибок не добавляются.

Основные коды proxy: `400/bad_request`, `408/request_timeout`,
`413/document_too_large`, `414/uri_too_long`, `431/request_headers_too_large`,
`502/backend_unavailable`, `503/service_unavailable`, `504/backend_timeout`.
Основные транспортные статусы дополнены в OpenAPI общим контрактом ApiFailure.

`API_PROXY_READ_TIMEOUT` по умолчанию `3660s`, выше максимально допустимого
бюджета генерации backend `3600s` с запасом на отправку результата. Это покрывает
и текущий профиль `1800s`/`600s`. Переменная доступна и в Compose, и при отдельном
запуске frontend-образа. SSE не ограничен этим значением по общей длительности:
важны интервалы между событиями/heartbeat. `proxy_buffering off` сохраняется.

В `backend/tests/infrastructure/test_nginx_proxy.py` закреплённый production Nginx
запускается с настоящими template/entrypoint и синтетическим HTTP upstream.
Проверяются default/custom timeout, ранний 400, превышение 20 МиБ, 502/504,
сохранение backend 413/503, единичные заголовки, API-границы и SSE дольше idle timeout.
Тесты входят в существующий backend-integration CI; БД и LLM этим проверкам не нужны.

## Пример рефакторинга

До, в роутере диаграмм (та же структура повторялась в эскизах):

```python
return Response(
    content=preview if file_format == "svg" else result.projection.puml,
    media_type="image/svg+xml" if file_format == "svg" else "text/plain; charset=utf-8",
    headers={
        "Content-Disposition": f'inline; filename="view-{view_id}-{message_id}.{file_format}"',
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    },
)
```

После:

```python
return diagram_response(
    preview,
    result.projection.puml,
    f"view-{result.projection.view_id}-{message_id}",
    file_format,
    download=as_attachment,
)
```

## Устранённое дублирование

Сравнение с базовой `main` (`58ee957`), без генерируемых OpenAPI/TypeScript:

| Измерение | До | После |
| --- | --- | --- |
| Прямая сборка файлового `Response` | 5 мест в роутерах | 1 общая функция |
| Выбор SVG/PlantUML, MIME и имени | 2 реализации | 1 функция |
| Установка Cache-Control внутри JSON-роутеров | 7 | 0 |
| Способы кодирования Content-Disposition | 3 | 1 |
| Контракты бинарных файлов в OpenAPI | 3 из 7 зарегистрированных маршрутов | 7 из 7 |

Точные результаты unit, HTTP, архитектурных, интеграционных, frontend и CI-проверок
фиксируются в описании PR. Новые HTTP-тесты используют собранное `create_app()`
и подменяют только публичные сервисные границы; база и LLM им не нужны.
