# PR 35: приёмка независимого ревью, 1 декабря 2026

Проверяемая база: `949884ac9d2078efe8eb139189e6781f9bbe4969`.
Ветка: `codex/cloud-llm-support`. Merge и auto-merge не выполняются.

## Безопасная конфигурация и транспорт

Launcher сохраняет исходные права `config/` = 0700, `app.yaml` = 0600.
Проверенная отдельная копия монтируется read-only: каталог 0755, YAML 0644.
Секретные поля отклоняет существующий backend validator до публикации копии.
Проверены API-ключ в YAML, database password, неверные/повторные поля, YAML syntax,
символические ссылки, ошибки назначения, атомарная публикация, предыдущий
snapshot и umask 077. Отдельный OS-level эксперимент с тестовым ключом
подтвердил `PermissionError` при чтении отклонённого YAML контейнером UID 10001;
launcher завершился с кодом 2 до Compose, права 0700/0600 сохранены. Некорректный YAML с ключом остаётся приватным; копия
не создаётся и предыдущая корректная копия не заменяется.

`--transport` явно выбирает подготовку и cloud overlay. Управление без флага
использует базовый Compose и не интерполирует обязательные cloud-переменные.
Проверки parser/exit/редактирования ошибок используют реальный тестовый Docker CLI
на границе subprocess, а не воспроизводят алгоритм launcher в моках.
Compose config проверяется штатным CLI без запуска Docker daemon.

## Два реальных Compose-проекта с fake-llm

Запущены `saa-review-a` и `saa-review-b` с разными project names, image tags,
сетями, тремя volumes и четырьмя опубликованными портами:

| Проект       | Backend | Frontend | Fake LLM | PostgreSQL |
| ------------ | ------: | -------: | -------: | ---------: |
| saa-review-a |   18000 |    18080 |    18001 |      15433 |
| saa-review-b |   19000 |    19080 |    19001 |      16433 |

Через HTTP созданы чаты `Isolation a/b`, разные тексты документов и отдельные
Git-backed задачи. Доступ к чужим chat/document/task ID даёт 404. Разные
repository IDs и task branch refs подтверждены через публичные ответы;
содержимое FileStorage прочитано через download endpoint.

После `stop`, затем `down` проекта A проект B продолжал отдавать прежние данные.
ID его backend-контейнера и image reference до/после совпали. PostgreSQL,
GitStorage и FileStorage второго проекта не менялись. Gemini в этом опыте
не использовалась.

Для **каждой** команды `ps`, `logs`, `stop`, `down` проекта A установлены
неразрешимые HTTP/HTTPS proxy, отсутствующий CA и удалён API-key environment.
Все четыре команды завершились с кодом 0; A действительно остановлен/удалён,
B сохранил работоспособность. Volumes A сохранены для проверки durability. После live Gemini и пересоздания
контейнеров те же четыре команды повторены с одновременно отсутствующим
`config/app.yaml`: также четыре кода 0. Исходный YAML восстановлен с теми же
правами 0600, каталог остался 0700; B по-прежнему отдаёт прежние данные.

### Воспроизведение

Используйте [команды запуска двух проектов](../deployment.md#параллельные-compose-проекты-и-worktrees)
с именами/портами выше. Для Git provision на этих **одноразовых** стендах:

```sh
uv run --locked --project backend python -m tools.cloud_compose -p saa-review-a exec -T -w /app backend python -m tools.diagram_demo prepare
uv run --locked --project backend python -m tools.cloud_compose -p saa-review-b exec -T -w /app backend python -m tools.diagram_demo prepare

curl --noproxy '*' -fsS http://127.0.0.1:18080/api/chats -H 'Content-Type: application/json' -d '{"title":"Isolation a"}'
curl --noproxy '*' -fsS http://127.0.0.1:19080/api/chats -H 'Content-Type: application/json' -d '{"title":"Isolation b"}'
curl --noproxy '*' -fsS 'http://127.0.0.1:18080/api/documents?operation_id=20000000-0000-4000-8000-000000000001&filename=a.txt' -H 'Content-Type: text/plain' --data-binary 'Private data for project a'
curl --noproxy '*' -fsS 'http://127.0.0.1:19080/api/documents?operation_id=20000000-0000-4000-8000-000000000002&filename=b.txt' -H 'Content-Type: text/plain' --data-binary 'Private data for project b'
curl --noproxy '*' -fsS http://127.0.0.1:18080/api/projects/10000000-0000-4000-8000-000000000001/tasks -H 'Content-Type: application/json' -d '{"operation_id":"20000000-0000-4000-8000-000000000003","title":"Git isolation a"}'
curl --noproxy '*' -fsS http://127.0.0.1:19080/api/projects/10000000-0000-4000-8000-000000000001/tasks -H 'Content-Type: application/json' -d '{"operation_id":"20000000-0000-4000-8000-000000000004","title":"Git isolation b"}'
```

Сохраните ID из ответов. Сверьте `GET /api/chats/{id}`,
`GET /api/document-versions/{version_id}/content`, `GET /api/tasks/{task_id}` на
своём и чужом endpoint. До/после остановки сравните те же ответы B и
`docker inspect saa-review-b-backend-1 --format '{{.Id}} {{.Config.Image}}'`.
Для каждой management-команды, включая `stop` и `down`:

```sh
env -u SAA_LLM__API_KEY \
  HTTP_PROXY=http://unresolvable.invalid:80 HTTPS_PROXY=http://unresolvable.invalid:80 \
  http_proxy=http://unresolvable.invalid:80 https_proxy=http://unresolvable.invalid:80 \
  SSL_CERT_FILE=/absent-ca.pem CLOUD_COMPOSE_CA_FILE=/absent-ca.pem \
  backend/.venv/bin/python -m tools.cloud_compose -p saa-review-a stop
```

## Реальная Gemini

Из backend-контейнера, модель `gemini-3.5-flash-lite`, TLS включён:

| Проверка            | Наблюдаемый результат                                      | Время, с |
| ------------------- | ---------------------------------------------------------- | -------: |
| HTTPX               | HTTP 200; строгий envelope; content OK; finish_reason stop |    0,867 |
| status()            | available=true; исходный model ID сохранён                 |    0,140 |
| LangChain streaming | OK; 3 chunk; finish=stop; чистый выход stream              |    0,528 |
| native_json_schema  | count=7; Pydantic decode; finish_reason=stop               |    0,712 |
| json_text           | count=7; Pydantic decode; finish_reason=stop               |    0,571 |

Диагностический профиль сохраняет service reserve 256 и выделяет до 128 токенов
ответа: общий output_limit 384. Существующий контракт требует
`output_limit > service_tokens` и `context_window > output_limit + service_tokens`.
Некорректные профили отклоняются до запросов. Минимальный HTTPX-запрос ограничен
128 токенами. SDK retry отключён, автоматической смены модели нет.

HTTP workflow через frontend/backend завершён: `completed`, `OK`,
`incomplete=false`, модель `gemini-3.5-flash-lite`, 1,070 с. После
`--force-recreate --wait` всех контейнеров получен точно тот же снимок
chat/messages/runs. Дополнительно прочитаны неизменные FileStorage bytes и Git
head ранее созданной задачи. Повторная генерация для проверки durability не нужна.

## Проверки регрессий и ограничения

Адресные тесты: 91 passed (launcher, Compose config, smoke, DI lifecycle).
Общие HTTPX-клиенты проверены при нормальном закрытии, исключении в APP scope
и ошибке конструирования второго клиента: первый клиент закрывается.
Независимый code reviewer нашёл принятие текста после terminal stop; добавленный
тест `O/stop → K` сначала падал, после исправления проходит. Пустой usage chunk
после `stop` остаётся допустимым.

Контролируемые временные мутации (исходники восстановлены, тесты снова зелёные):

| Возвращённый дефект                   | Наблюдаемый результат                      |
| ------------------------------------- | ------------------------------------------ |
| chmod source перед валидацией YAML    | 5 FAIL: права ошибочного YAML расширились  |
| обязательный transport для управления | 4 FAIL: down/stop/ps/logs блокируются      |
| принятие текста без finish=stop       | 1 FAIL: поток без terminal reason принят   |
| бюджет 128 при service reserve 256    | 5 FAIL до исправления соотношения бюджетов |
| текст после stop                      | 1 FAIL до добавления terminal guard        |

Окончательные quality/CI результаты публикуются вместе с итоговым SHA в описании
PR. Full включает fast; на этой VM проверка выполняется в одноразовой копии
857 исходных файлов с тем же содержимым, поскольку оригинальные config 0700/0600
сохранены. Права менялись только у сгенерированной копии после проверки YAML.
Для full используются подготовленные backend/frontend/fake-llm images и
отдельный quality Compose project, а не живой Gemini-стенд. Обычные unit/integration/E2E используют fake-llm;
ни один обязательный CI job не вызывает этот live smoke.

Windows, LM Studio, GPU/vLLM и долговременное поведение внешнего поставщика
не проверялись этой Linux Cloud-приёмкой. Credentials, сертификаты и полные
диагностические логи в Git не публикуются.
