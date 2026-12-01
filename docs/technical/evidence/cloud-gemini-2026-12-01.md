# Gemini из backend-контейнера в Codex Cloud

Проверено 1 декабря 2026 года. Первичный эталон: `gemini-3-flash-preview`;
для финального запуска вручную выбрана `gemini-3.5-flash-lite`.
Endpoint: `https://generativelanguage.googleapis.com/v1beta/openai/`.
Биллинг не подключался, модель автоматически не менялась, TLS проверялся.

## Изолированный транспорт

Один HTTPX-скрипт выполнен на VM и в backend-образе от UID 10001.
Использовались `trust_env=True`, один системный CA bundle и заголовок
`Authorization: Bearer <значение binding SAA_LLM__API_KEY>`; значение
секрета в отчёт и Git не записывалось. Подставное значение передано без
изменения. HTTP 200 подтверждает принятую поставщиком аутентификацию;
фактический API-ключ из proxy не извлекался.

Одинаковый запрос: `POST chat/completions`, user message
`Reply with exactly: OK`, `temperature=0`, `max_tokens=128`, timeout 60 секунд.
SHA-256 JSON с отсортированными ключами:
`907a7978d3f022eb8597f9f520110c68c8136638b96fca925180b00b3581787a`.

| Место | HTTP | Ответ | Время |
| --- | --- | --- | --- |
| VM, сохранённый эталон | 200 | `OK` | 1,221 с |
| Backend-образ, тот же скрипт | 200 | `OK` | 27,644 с |

Заголовков request-id/trace-id в этих ответах не было. Response IDs:
`OAYPa-muLsnCodAPyc3CuQ4` (VM), `dwYPa6-WOJvHodAPrvv0iQU` (контейнер).
Безопасные JSON-свидетельства сохранены локально в игнорируемом `.build/`:
`transport-vm.json`, `transport-container.json`.

Ошибки, подтверждённые отдельно:

- Обычный shell sandbox возвращал `ConnectError: Operation not permitted`;
  тот же запрос с разрешённым сетевым исполнением успешен. Это ограничение
  shell sandbox, а не ответ Gemini.
- Исходный Docker build падал при скачивании Python-зависимостей с
  `invalid peer certificate: UnknownIssuer`. Тот же build с CA bundle через
  BuildKit secret прошёл. TLS не отключался.
- Runtime-файлы из checkout имели права 600, каталог config — 700.
  Получены конкретные `Permission denied` для fake LLM `server.py`
  и nginx template/его каталога; режим config также не давал читать его UID 10001.
  Исправлены права только нужных несекретных
  файлов и каталогов; секреты не открывались для чтения.
- Healthcheck nginx возвращал HTTP 403 от proxy при запросе localhost,
  несмотря на NO_PROXY. Тот же BusyBox wget с `-Y off` завершился с кодом 0;
  healthcheck исправлен на явное прямое соединение.

DNS proxy и чтение CA внутри диагностического контейнера проверены отдельно.
На изолированном этапе генерация успешна, поэтому смена модели и попытка
с большим timeout не понадобились. Ошибок поставщика в этой серии не было.

## Реальная приёмка адаптеров

Команда в собранном и запущенном backend:

```sh
python -m tools.cloud_compose exec -T -w /app backend python -m tools.llm_smoke --live
```

| Проверка | Результат | Время |
| --- | --- | --- |
| Минимальный HTTPX через DI transport | HTTP 200, `OK` | 1,578 с |
| Существующий `status()` | `available=true`, исходный ID модели сохранён | 0,131 с |
| Существующий LangChain chat adapter, streaming | `OK`, 3 chunk | 25,947 с |
| `native_json_schema` | `{"count":7}`, Pydantic validation, `stop` | 34,470 с |
| `json_text` | `{"count":7}`, Pydantic validation, `stop` | 1,685 с |

Скрипт использует реальные фабрики AppProvider/ExtractionProvider и их общую
пару HTTPX-клиентов. Генерации идут последовательно, SDK retries отключены.
Вывод с результатами: `.build/live-acceptance.jsonl`.

Полный HTTP workflow через frontend → backend → worker → Gemini → PostgreSQL
завершился `completed`, `content="OK"`, `incomplete=false`, `error_code=null`
за 6,107 с. Frontend и `/api/health/ready` вернули HTTP 200.

После пересоздания сервисы здоровы, история сохранилась. Два последующих run
исходной preview-модели завершились `llm_unavailable`; в backend HTTP logs
зафиксированы 503. Тела именно этих ответов не сохранились, поэтому их источник
до конкретного proxy/upstream участка не установлен. Последующий идентичный
минимальный запрос исходной модели снова дал HTTP 200, `OK`, 14,455 с.

Разрешённая ручная проверка другой бесплатной модели:

- Каталог содержит `models/gemini-2.5-flash-lite`, но генерация вернула
  JSON error `404 NOT_FOUND`: модель больше недоступна новым пользователям.
  API указал замену `models/gemini-3.5-flash-lite`. Это ошибка доступности
  конкретной модели у поставщика, не DNS/TLS/подключения к proxy.
  Время 0,216 с, request-id отсутствует; отфильтрованное тело сохранено в
  `.build/transport-alternate-free.json`.
- `gemini-3.5-flash-lite`: HTTP 200, `OK`, 0,774 с, response ID
  `bAsPa6DhGKuH6tkP_ejgiAU`; `.build/transport-current-free.json`.
- Переменная `SAA_LLM__MODEL` явно переопределена при Compose-запуске.
  Автоматического fallback в коде нет. Каталог `/models` не гарантирует
  фактическую доступность каждой записи для конкретного аккаунта.

Весь live smoke повторён на выбранной `gemini-3.5-flash-lite`:

| Проверка | Результат | Время |
| --- | --- | --- |
| Минимальный HTTPX | HTTP 200, `OK` | 0,484 с |
| `status()` | `available=true` | 0,103 с |
| LangChain streaming | `OK`, 3 chunk | 0,505 с |
| `native_json_schema` | `{"count":7}`, `stop` | 0,577 с |
| `json_text` | `{"count":7}`, `stop` | 0,587 с |

Доказательство: `.build/live-final-model.jsonl`. Проверены оба адаптера
на обеих моделях; стоимость/биллинг кодом не менялись.

Финальный воспроизводимый запуск:

```sh
export SAA_LLM__MODEL=gemini-3.5-flash-lite
python -m tools.cloud_compose up -d --force-recreate --wait
```

После него backend, frontend, fake-llm, PostgreSQL и PlantUML — healthy;
миграция завершилась с кодом 0. Frontend и readiness снова вернули HTTP 200,
история прежнего чата сохранена. Новый run через HTTP API завершился за
1,529 с: `completed`, `content="OK"`, `incomplete=false`, `error_code=null`,
`model="gemini-3.5-flash-lite"`. Run ID:
`14c9b6ad-6746-4164-b7d4-da0007575c28`.
Свидетельства: `.build/cloud-final-model-recreate.log`,
`.build/app-final-model-restart.jsonl`.

## Изменения и воспроизведение

- Типизированный `llm.trust_env` по умолчанию false, opt-in через
  `SAA_LLM__TRUST_ENV=true`; настройка исключена из сохраняемого профиля.
- Одна application-scoped пара HTTPX-клиентов для двух адаптеров;
  закрытие проверяется вместе с закрытием DI-контейнера.
- `status()` сравнивает ID без начального `models/`, не меняя generation ID.
- CA сборки передаётся BuildKit secret; CA runtime монтируется read-only.
  Проверено от UID 10001: runtime CA и config читаются, build secret отсутствует.
- Отдельные overlay/launcher вычисляют proxy адрес при каждом запуске,
  дополняют NO_PROXY внутренними сервисами и не создают файлов с секретами.
- `COPY --chmod` и права нужных каталогов устраняют зависимость образов
  nginx/fake-llm от umask checkout.

Команды запуска, повторного создания и остановки находятся в
[deployment.md](../deployment.md#codex-cloud-с-proxy-и-ca).

## Автоматическая проверка

- `tools.quality backend-unit`: 806 passed, 1 skipped (Windows-specific path).
- `tools.quality backend-integration`: 428 passed; отдельные PostgreSQL/Git/
  FileStorage и fake-llm, без реального Gemini. Четыре предупреждения Alembic
  относятся к legacy `prepend_sys_path` в тестах исторических миграций.
- `tools.quality backend-static`: passed, включая strict Mypy, Ruff, Pylint,
  Bandit, complexity и 6 архитектурных import contracts.
- Frontend image: `pnpm typecheck` и `pnpm build` успешны.
- YAML lint, ссылки Markdown и `git diff --check`: passed.
- Регрессионный тест проверяет префикс в обе стороны, отсутствие/чужую модель
  и исходный ID на generation request. Отдельно проверены default/opt-in
  транспорта, исключение его из профиля, общий lifecycle и CA permissions.
- Контролируемое возвращение старого сравнения ID: 2 failed, 4 passed;
  после восстановления исправления: 6 passed. Код мутации не оставлен.
- Проверка итогового образа: API-key env и session `SSL_CERT_FILE` отсутствуют;
  `/run/cloud-ca.pem` и `/run/secrets/proxy_ca` отсутствуют без runtime mounts.
  В изменённых файлах не найдены значение secret binding или PEM-сертификаты.

## Ограничения

Cloud launcher рассчитан на Linux VM с IPv4 HTTP CONNECT proxy. URL самого proxy
со схемой HTTPS явно отклоняется, поскольку замена имени на IP нарушила бы
проверку его TLS hostname. Общий HTTPX-транспорт приложения схемы proxy не
ограничивает. CA bundle должен читаться non-root пользователем контейнера.

Нативный Windows и реальный LM Studio в этой VM не запускались. Их прямой
транспорт сохранён по умолчанию; POSIX permission tests исключены на Windows.
Доступность бесплатной модели и её квота остаются внешними условиями.
Внешний smoke выполняется только явно с `--live`; обычный CI использует fake LLM.

## Самостоятельное ревью перед PR

Ветка `codex/cloud-llm-support` создана от `main` на
`859d118b5eb81a1956a5189378915809e72eeb57`. Изменения открытых PR 33/34
не переносились; конфликт CHANGELOG при переносе разрешён сохранением
обеих независимых записей. Изменений Application/Domain относительно базы нет.

- Clean Architecture/DIP: HTTPX и SDK остаются в DI/Infrastructure за
  существующими application-портами; Cloud/Gemini не становятся зависимостями
  прикладных сценариев или предметной модели. Публичные контракты не меняются.
- SRP/KISS: launcher только готовит окружение и вызывает Compose. Ограничение
  IPv4 HTTP CONNECT явно задокументировано; дополнительные provider adapters,
  fallback, зависимости и универсальный сетевой framework не добавлены.
- DRY и lifecycle: одна пара клиентов на APP scope вместо отдельной пары
  каждого адаптера. AsyncExitStack владеет закрытием обоих клиентов, включая
  частично завершённую инициализацию; SDK не получает отдельный transport.
- Конфигурация: boolean со значением false по умолчанию; transport исключён
  из сохраняемого generation profile. YAML/env precedence и исходный model ID
  сохранены. Локальный LM Studio/fake-llm не требуют Cloud overlay.
- Безопасность: ключ передаётся окружением runtime, CA — secret/mount, команды
  запуска не используют shell interpolation секретов. Несекретная YAML config
  и runtime assets доступны non-root; secrets directory не меняется.
- Публикация: только исходники, тесты, примеры без ключей и очищенное текстовое
  свидетельство. Фактический HTTP secret binding, PEM, `.build/`, временные
  файлы и диагностические логи исключены. Полные логи остаются локальными.

Критических/важных архитектурных замечаний после самостоятельного ревью нет.
Обязательные GitHub checks проверяются на итоговом SHA PR, а live-приёмка
выше остаётся датированным измерением, не гарантией будущей квоты провайдера.
