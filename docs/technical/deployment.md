# Развёртывание и сохранность

[Навигация](README.md) · [Конфигурация](configuration.md) · [Протокол хранения](backend.md)

## Минимальная поставка

`docker-compose.yml` поставляет frontend, backend, PostgreSQL, внутренний PlantUML Server и fake LLM; `docker-compose.vllm.yml` добавляет vLLM. PostgreSQL, Git и файлы имеют отдельные volumes. LocalFileStorage хранит неизменяемые оригиналы, PostgreSQL — метаданные версий, разбор, A-01 и checkpoints LangGraph. Git CLI включён в backend-образ; предметные Git/S3-адаптеры относятся к следующим этапам.

Основной локальный запуск:

```sh
docker compose -f docker-compose.yml up -d --build --wait
```

Запуск с локальной моделью:

```sh
docker compose -f docker-compose.yml -f docker-compose.vllm.yml up -d
```

Второй файл добавляет сервер `vllm` в ту же Docker-сеть; backend получает `http://vllm:8000/v1`. Веса GGUF и tokenizer подключаются read-only с хоста, автоматическая загрузка весов отключена. Образ и небольшие tokenizer/config-файлы нужно подготовить заранее; команды приведены ниже. `localhost` внутри backend-контейнера обозначает сам backend. Адрес и модель меняются в настройках без переписывания backend.

| Ресурс          | Назначение                                                            | Сохранность                                                     |
| --------------- | --------------------------------------------------------------------- | --------------------------------------------------------------- |
| Frontend        | Vite dev server или Nginx со статической SPA                          | Без предметных данных и секретов                                |
| Backend         | FastAPI, управляемые runs и адаптеры; рендеринг через внутренний HTTP | Один worker в MVP; temp отдельно от durable data                |
| PostgreSQL      | Операционное состояние, сообщения, runs, journal и checkpoints графа  | Отдельный volume, Alembic migrations                            |
| PlantUML Server | Локальная генерация SVG, доступ только backend                        | Без предметных данных, временный каталог и лимиты ресурсов      |
| Git volume      | Резерв для будущего общего архитектурного repo                        | Предметная запись в Git в PR 2 не выполняется                   |
| File storage    | Immutable документы и вложения до 20 MiB                              | Local volume с проверкой SHA-256/размера; S3 пока не реализован |

LangGraph StateGraph в PR 2 выполняет подготовку контекста, извлечение по частям, объединение, проверку и сохранение через Application. AsyncPostgresSaver сохраняет промежуточное выполнение; ожидание ответа человека добавляется в PR 3. Обычный чат работает без графа. Redis, task broker, Kubernetes и vector database не требуются. Kafka и 2FA из примера — свойства проектируемой системы, не сервисы помощника.

## Codex Cloud с proxy и CA

Обычный локальный запуск ниже сохраняет прямой транспорт LLM. Для облачной VM
с предоставленными `HTTP_PROXY`/`HTTPS_PROXY`, `SSL_CERT_FILE`,
`SAA_LLM__BASE_URL`, `SAA_LLM__MODEL` и `SAA_LLM__API_KEY` используйте
отдельный overlay через launcher из корня репозитория:

```sh
# Явный выбор модели, проверенной в этой Cloud VM; автоматического fallback нет.
export SAA_LLM__MODEL=gemini-3.5-flash-lite
uv run --locked --project backend python -m tools.cloud_compose --transport up -d --build --wait
uv run --locked --project backend python -m tools.cloud_compose exec -T -w /app backend python -m tools.llm_smoke --live
uv run --locked --project backend python -m tools.cloud_compose --transport up -d --force-recreate --wait
uv run --locked --project backend python -m tools.cloud_compose ps
```

Флаг `--transport` ставится первым и нужен для cloud build/up/recreate: launcher
разрешает IPv4-адрес proxy на VM, проверяет CA и готовит конфигурацию. Без этого
флага launcher передаёт аргументы базовому Compose без подготовки транспорта.
Так `down`, `stop`, `ps`, `logs` и `exec` работают без DNS proxy, CA, API-ключа
и файлов для нового запуска. Обязательная интерполяция cloud overlay к этим
командам не применяется. Запускать cloud `up` нужно именно с `--transport`;
обычный `up` без флага использует локальную базовую конфигурацию.
Все оставшиеся аргументы (`-p`, `--env-file`, сервисы и флаги команды) получает
Docker Compose без собственного разбора команд. Новых dotenv с ключом или
закреплённого proxy IP нет. CA берётся из `CLOUD_COMPOSE_CA_FILE`, затем `SSL_CERT_FILE`,
иначе из системного `/etc/ssl/certs/ca-certificates.crt`; bundle должен читаться
пользователем контейнера. Он доступен сборке через BuildKit secret, а backend
и миграциям — через read-only mount `/run/cloud-ca.pem`. CA не копируется в слои
образов и не коммитится. Проверка TLS остаётся включённой.

Launcher рассчитан на IPv4 `http://` CONNECT proxy текущей Cloud VM, в том числе
для HTTPS-запросов к модели. URL proxy со схемой `https://` отклоняется до
соединения: замена имени такого proxy на IP нарушила бы проверку имени в его
TLS-сертификате. Сам HTTPX-транспорт приложения не вводит этого ограничения.

Overlay включает `SAA_LLM__TRUST_ENV=true` для обеих LLM-фабрик. Общая пара
HTTPX-клиентов закрывается вместе с DI-контейнером. Значение по умолчанию `false`
сохраняет работу локальных моделей и LM Studio без ambient proxy/CA. Настройка
транспорта не изменяет сохранённые профили генерации и их digest.

`NO_PROXY`/`no_proxy` сохраняют исходные исключения и включают localhost,
`127.0.0.1`, `::1`, внутренние Compose-сервисы и `host.docker.internal`.
Healthcheck frontend явно использует `wget -Y off`, поскольку BusyBox wget
может игнорировать эти исключения; запрос к localhost всегда прямой.
Launcher сохраняет права исходного `config/` и `config/app.yaml`, в том числе
0700/0600. Только неизменяемая приватная копия YAML проверяется существующими
`read_yaml`/`validate_keys` и Pydantic-моделью `Settings` backend; запрещённые
секретные поля и некорректные значения, включая credentials или query в
`llm.base_url`, отклоняются до публикации. Проверенная копия атомарно записывается в ignored
`.build/cloud-config/app.yaml` (0644), отдельный новый каталог получает 0755
независимо от umask. Runtime монтирует этот каталог read-only вместо исходного.
Другие файлы из `config/`, `secrets/`, ключи и сертификаты туда не копируются.
Source и каталоги назначения открываются с `O_NOFOLLOW`; символические ссылки
не используются. Уже существующий приватный snapshot-каталог не получает более
широких прав: launcher отклоняет такой каталог. Временная проверочная копия
находится в приватном каталоге и удаляется даже при ошибке; отклонённый YAML
не заменяет предыдущий snapshot. Секреты передаются как переменные окружения,
а не build args; доступ к Docker daemon считается доверенным.

По умолчанию используются порты VM `18080` (frontend), `18000` (backend),
`18001` (fake LLM), `15433` (PostgreSQL); существующие `COMPOSE_*_PORT` имеют
приоритет, включая Compose `--env-file`. Порты задаёт overlay через штатный
`!override` (Compose 2.24.4+), поэтому старые базовые порты не добавляются.
Публикация остаётся на `127.0.0.1`. Для изменения слушателя frontend
используйте существующий `COMPOSE_FRONTEND_LISTEN_PORT`.

`tools.llm_smoke --live` делает реальные запросы к выбранной модели без
автоматических повторов или смены модели: минимальный HTTPX, `status()`,
LangChain streaming и оба режима structured output. Успех требует текста `OK`,
`finish=stop` и нормального закрытия потока; `length`, отсутствие terminal chunk,
отказ или обрыв после текста не считаются успехом. HTTPX-ответ проходит строгую
Pydantic-проверку envelope, content, refusal и finish_reason. Диагностический
output budget — до 128 токенов ответа плюс настроенный `service_tokens`,
но не больше `output_limit`;
сохраняются `context_window`/`service_tokens`, профиль без входного бюджета
или полезного выходного бюджета отклоняется до первого запроса. Structured-проверка использует существующие
DI-контракты `StructuredModel`/`ResponseDecoder`. Обычные quality gates
его не вызывают и не требуют внешнего API. Перед запуском убедитесь, что
выбрана модель с доступной бесплатной квотой. Остановка без удаления данных:

```sh
uv run --locked --project backend python -m tools.cloud_compose down
```

### Аварийное управление без синхронизации зависимостей

Если proxy или registry недоступны, используйте уже установленный Python из
`backend/.venv` напрямую вместо `uv run`. Из корня репозитория:

```sh
backend/.venv/bin/python -m tools.cloud_compose -p solutionarchitectai ps
backend/.venv/bin/python -m tools.cloud_compose -p solutionarchitectai logs --tail=100
backend/.venv/bin/python -m tools.cloud_compose -p solutionarchitectai stop
backend/.venv/bin/python -m tools.cloud_compose -p solutionarchitectai down
```

Здесь нет синхронизации зависимостей и `--transport`: команды используют базовый
Compose и не требуют proxy DNS, CA, API-ключа или нового config snapshot. В Windows
путь к установленному Python — `backend/.venv/Scripts/python.exe`; Cloud launcher
проверен на Linux. Если virtualenv отсутствует, установленный Docker CLI позволяет
выполнить `docker compose -f docker-compose.yml -p solutionarchitectai down`
без Python. Для другого проекта замените имя после `-p`.

### Параллельные Compose-проекты и worktrees

Compose выводит имя проекта из каталога checkout. Для параллельных задач задайте
разные `-p` или `COMPOSE_PROJECT_NAME` и разные опубликованные порты. `-p` имеет
приоритет над переменной. Используйте одно и то же имя для up/exec/down;
не применяйте к своему стенду имя соседнего проекта. Автораспределения портов нет.

При смене project name Compose использует новые пустые volumes. Старые volumes
сохраняются, но данные автоматически не переносятся. Для прежнего стенда задайте
старое имя `solutionarchitectai`, чтобы повторно подключить
`solutionarchitectai_postgres-data`, `solutionarchitectai_git-data` и
`solutionarchitectai_file-data`:

```sh
export COMPOSE_PROJECT_NAME=solutionarchitectai
uv run --locked --project backend python -m tools.cloud_compose --transport up -d --build --wait
backend/.venv/bin/python -m tools.cloud_compose ps
# Либо указывайте -p solutionarchitectai во всех командах.
```

Перед запуском проверьте имена через `docker volume ls`. Сохраните одно project
name для up/exec/stop/down. Не выполняйте `down -v` для нужных данных; обычный
`down` сохраняет volumes. Переход к новому имени требует отдельного переноса или
восстановления данных из резервной копии при остановленном приложении.

```sh
# В worktree A; fake-llm, без запросов к Gemini.
export SAA_LLM__BASE_URL=http://fake-llm:8000/v1
export SAA_LLM__MODEL=fake-chat SAA_LLM__API_KEY=local-no-external-key
uv run --locked --project backend python -m tools.cloud_compose --transport -p task-a up -d --build --wait

# В worktree B; это отдельное shell-окружение с теми же fake-llm настройками.
export COMPOSE_BACKEND_PORT=19000 COMPOSE_FRONTEND_PORT=19080
export COMPOSE_FAKE_LLM_PORT=19001 COMPOSE_POSTGRES_PORT=16433
uv run --locked --project backend python -m tools.cloud_compose --transport -p task-b up -d --build --wait

# Управление не требует подготовки внешнего транспорта.
uv run --locked --project backend python -m tools.cloud_compose -p task-a stop
uv run --locked --project backend python -m tools.cloud_compose -p task-b ps
uv run --locked --project backend python -m tools.cloud_compose -p task-a down
```

Каждому проекту принадлежат свои `postgres-data`, `git-data`, `file-data` и сети.
Mutable image tags backend/frontend/fake-llm используют вычисленное Compose имя,
включая `-p`; пересборка другого worktree не перемещает эти tags. Пара
backend/migrate одного проекта использует один image. Pinned PostgreSQL/PlantUML
можно безопасно переиспользовать. `QUALITY_IMAGE_PREFIX` — явное переопределение
для подготовленных CI images; не задавайте одинаковое значение для независимых
разрабатываемых стендов. Один worktree имеет собственный config snapshot;
обычные данные всегда разделяются Compose volumes, а не каталогом исходников.
`down` сохраняет volumes, `down -v` удаляет данные только выбранного проекта.

Данные для воспроизведения и результаты остановки при сломанном транспорте:
[приёмка независимого ревью](evidence/cloud-review-2026-12-01.md).

## Сеть и локальная разработка

Браузер обращается к относительному `/api`; Vite proxy/Nginx маршрутизирует запросы backend через Compose DNS. Deep links SPA возвращают index.html, API errors сохраняют собственные статус/JSON. SSE требует отключить buffering и согласовать proxy idle timeout; отмена server run — отдельный API. Backend не передаёт ключи в браузер. Для отдельного dev frontend задаётся конкретный CORS origin, не wildcard с credentials.

Nginx использует `API_PROXY_READ_TIMEOUT` (необязательная переменная `.env`/контейнера),
по умолчанию `3660s`: максимальный разрешённый бюджет генерации backend `3600s`
и минута на завершение ответа. Текущий профиль `config/app.yaml` задаёт `600s` на
вызов LLM и `1800s` на операцию. Proxy не читает YAML приложения: default покрывает
весь допустимый диапазон. Это timeout между чтениями upstream, а не ограничение
общей длительности SSE; heartbeat сохраняет соединение. Значение ниже бюджета
синхронной операции может преждевременно вернуть `504`.

Собственные ошибки Nginx для распознанных API URI возвращают JSON `{"code":"..."}`
с исходным статусом: например, `413/document_too_large`, `502/backend_unavailable`,
`504/backend_timeout`. У них `Cache-Control: private, no-store`, `nosniff` и
`Referrer-Policy: same-origin`. Лимит тела `20m` соответствует лимиту файлов backend
в 20 МиБ. `proxy_intercept_errors off` сохраняет тела и дополнительные поля ошибок
FastAPI. При наличии upstream Cache-Control Nginx не добавляет второй заголовок;
fallback действует только на API без такого поля. Ошибки frontend остаются HTML.
Подробности и проверки: [HTTP-ответы Presentation](http-responses.md).

Локальная разработка использует bind mounts кода и hot reload; поставляемые образы — immutable multi-stage images, статический frontend без Node runtime, backend без dev tools/reload. Версии и lock-файлы фиксируются при реализации. Порты локальной разработки публикуются на loopback. Удалённая эксплуатация требует отдельно согласованных auth/access/data правил; этот документ их не утверждает.

Dishka lifespan закрывает clients/pools/tasks. Alembic migrations и первый `AsyncPostgresSaver.setup()` выполняются до readiness управляемой инициализацией, а не конкурентно каждым worker. [Compose service_healthy](https://docs.docker.com/compose/how-tos/startup-order/) задаёт ожидание PostgreSQL; сам порядок старта готовности не гарантирует. Readiness проверяет schema version, DB/Git/file access и pending recovery. Liveness проверяет процесс; LLM availability показывается отдельно degraded, не скрывает историю. Health check не запускает генерацию/JVM каждый раз.

## Будущий production в Red Hat OpenShift

Решение заказчика: локально разработчик запускает **Docker Compose**, в будущем production запускается в **Red Hat OpenShift**. Compose не переносится в кластер как production-механизм. Используются контейнерные образы компонентов и платформенное управление сервисами; manifests/Helm и новая инфраструктура этим PR не создаются.

При реализации учитываются [рекомендации Red Hat по образам](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/images/creating-images):

- Непривилегированный пользователь и потенциально произвольный UID; writable data/temp с корректными group permissions, без обязательного root, фиксированного домашнего каталога или записи в слои образа. Права и volume policy проверяются в целевом кластере; root/init chown не считаются универсальным решением.
- Конфигурация через разрешённые env, ConfigMap/Secrets и secret files по [единому приоритету Settings](configuration.md#приоритет-загрузки); секреты не входят в frontend bundle/images. Пути задаются конфигурацией, без привязки к диску конкретного узла.
- PostgreSQL и файловые данные — внешние сервисы либо подходящие persistent volumes; local files MVP не означают ephemeral filesystem production. S3-порт позволяет сменить реализацию без изменения предметной модели.
- Сервисные DNS/внутренние порты, контролируемый ingress/API и сетевые политики. LLM и PlantUML доступны backend; браузер напрямую к ним не обращается. SSE/proxy timeouts сохраняются.
- Раздельные readiness/liveness, ресурсы CPU/RAM, корректный shutdown. Alembic и инициализация checkpointer выполняются отдельным управляемым шагом до readiness, а не каждым replica при старте.
- PlantUML/JVM/Graphviz проверяются под произвольным UID: доступный temp/font cache, кириллица/шрифты, headless Java, memory/CPU/process limits и отсутствие привилегированных портов. Официальный Docker-образ не считается автоматически совместимым с ограничениями OpenShift; при необходимости адаптируется образ, а не ослабляются политики кластера.

### Git-репозитории архитектурных моделей

В первоначальной production-конфигурации Git-репозитории размещаются в сохраняемом хранилище OpenShift с проверенной POSIX-семантикой. Один активный экземпляр backend выполняет операции записи в Git; одновременная запись несколькими экземплярами и горизонтальное масштабирование пишущих backend не предусмотрены. Это явная граница начального развёртывания. Чтение и будущая схема масштабирования требуют отдельной проверки, но не меняют выбранный подход к записи.

PostgreSQL и файловое хранилище развёртываются с учётом сохранности данных. PersistentVolume сам по себе не обеспечивает резервное копирование, согласованность обновлений Git или отказоустойчивость. Права доступа, блокировки и атомарность файловых операций проверяются на выбранном storage class. Согласованное резервное копирование и восстановление Git, PostgreSQL и файлов описано ниже. Обычный S3 не используется как POSIX working directory Git.

## Локальный PlantUML: выбор способа выполнения

Проверены [официальный PlantUML Server и Docker-запуск](https://github.com/plantuml/plantuml-server), [HTTP/SVG API](https://plantuml.com/server), [CLI](https://plantuml.com/command-line), [профили безопасности](https://plantuml.com/security), [ArchiMate](https://plantuml.com/archimate-diagram) и [stdlib](https://plantuml.com/stdlib), 12 ноября 2026 года.

| Критерий      | Отдельный PlantUML Server                                                                  | CLI внутри backend или управляемого процесса                                                                                             |
| ------------- | ------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Сопровождение | Один дополнительный сервис; версии JAR/Java/Graphviz/шрифтов закреплены в образе рендерера | Нет HTTP-сервиса, но Java/Graphviz и обновления входят в backend-образ либо нужен собственный управляющий процесс                        |
| Изоляция      | Отдельные CPU/RAM/temp, сбой JVM отделён от API                                            | CLI в backend делит лимиты/файлы; subprocess не является контейнерной границей. Изоляция отдельным worker потребует своей инфраструктуры |
| Сеть и доступ | Внутренний HTTP только от backend, без публикации наружу; сетевые и renderer policies      | HTTP не нужен; subprocess со списком аргументов без shell, надзор/timeout/concurrency реализует backend                                  |
| Ресурсы       | Постоянная JVM использует память, избегает её старта на каждый render                      | JVM на каждый вызов проще, но дороже на серии запросов; долгоживущий CLI-процесс требует управления                                      |
| OpenShift     | Независимые лимиты и UID/temp checks рендерера; образ надо проверить/адаптировать          | Более тяжёлый backend, проверки arbitrary UID и Java выполняются вместе; отдельный процесс не устраняет их                               |
| Возможности   | Версия PlantUML/Graphviz/stdlib определяет ArchiMate и SVG                                 | Та же версия движка может дать те же возможности; HTTP не расширяет нотацию                                                              |

**Выбран отдельный PlantUML Server** как сервис основного локального Compose: цена одного внутреннего HTTP endpoint оправдана изоляцией JVM, ресурсами и независимым сопровождением. Backend вызывает его через rendering adapter; он не доступен браузеру и не хранит предметную модель. CLI остаётся альтернативой для пакетной генерации доверенной документации и не является основным runtime MVP. Эта PDF-сборка использует сохранённые SVG и не требует runtime-сервиса.

Безопасный план: backend формирует экранированную проекцию **проверенной предметной модели** по контролируемым шаблонам; непроверенный LLM `.puml` напрямую не рендерится. Запрещаются произвольные препроцессорные директивы, URL/file includes и пользовательские ссылки/ресурсы. Основной профиль — `SANDBOX` (без доступа к URL/файлам); необходимые определения ArchiMate поставляются с закреплённой stdlib, а доверенные шаблонные определения при необходимости разворачиваются до отправки, без открытия произвольных includes. Совместимость ArchiMate/шрифтов/Graphviz с этим профилем проверяется до поставки; fallback в LEGACY/UNSECURE/INTERNET недопустим. Если действительно потребуется file include, это отдельное узкое решение ALLOWLIST с единственным read-only каталогом доверенных шаблонов и без URL allowlist, не автоматическое ослабление.

Ограничиваются размер/сложность входа, время и число параллельных render, Java heap и CPU/RAM контейнера. Рендерер не получает Git/files/secrets volumes; исходящий сетевой доступ запрещается сетевой политикой среды. В Compose отсутствие published port ограничивает вход, но само по себе не запрещает исходящий трафик: изолированная внутренняя сеть рендерера и SANDBOX проверяются отдельно. Только backend в разрешённой сети вызывает renderer; в OpenShift доступ дополнительно ограничивается NetworkPolicy. Таймаут HTTP не гарантирует остановку работы JVM: требуются ограничения самого рендеринга. SVG фильтруется от активного содержимого и показывается как изображение с ограниченным content policy. Исходники не попадают во внешние публичные сервисы или журналы URL.

В PR 5 PlantUML строит изображение для чата по ID вида и валидному снимку модели с закреплёнными версиями шаблонов, движка и шрифтов. Для итогового комплекта выбирается точная согласованная Git-редакция. Обмен через ArchiMate Model Exchange XML потребует отдельного испытания в Archi. [Контракт проекции](domain-model.md#проверенная-проекция-вида)

## Локальные модели

Кандидат для дополнительного `docker-compose.vllm.yml` — vLLM с `openai/gpt-oss-20b`; эта модель не является обязательной для первого smoke на GPU 12 ГБ. [Карточка модели](https://huggingface.co/openai/gpt-oss-20b) указывает Apache-2.0, исходные веса с MXFP4-квантованием и ориентир 16 ГБ памяти для модели. Это не равняется достаточной VRAM для всего сервера: KV cache, контекст, параллелизм и runtime требуют запаса. Размер и форматы скачиваемых файлов фиксируются по конкретной ревизии модели. [Публикация vLLM](https://pypi.org/pypi/vllm/json) на 12 ноября 2026 года — 0.33.0; карточка модели содержит пример запуска vLLM, но с устаревшей предварительной сборкой. Перед реализацией закрепляются совместимые версии образа vLLM и модели и выполняется реальный smoke, включая загрузку и лицензию.

Для GPU-контейнера нужны совместимые драйвер NVIDIA, NVIDIA Container Toolkit/GPU runtime, Docker Compose с доступом к GPU и достаточно видеопамяти; конкретный профиль проверяется на целевом хосте. OpenAI-совместимый endpoint vLLM подключается через `langchain-openai` (`ChatOpenAI`, явные `base_url` и `model`). Пустое или локальное служебное значение ключа допустимо, если SDK требует поле, но действующий внешний ключ не нужен. HTTP-совместимость не доказывает поддержку `json_schema`, streaming, отмены и параметров конкретной модели: адаптер и выбранная модель проходят capability/quality smoke без скрытого fallback.

Для слабого оборудования предусмотрен отдельный профиль более компактной совместимой модели после проверки тех же контрактов. Демонстрационный fake LLM запускает интерфейс и workflow без inference, но не демонстрирует качество агентного проектирования. Успешный запуск любой модели на произвольном компьютере не обещается. Первый этап требует одного реального проверенного локального профиля, а не испытания всех кандидатов. Уже доступный LM Studio допускается для первого smoke через тот же OpenAI-совместимый порт; это не подтверждает работоспособность vLLM, которая проверяется отдельно. Не скачивать повторно веса без необходимости.

### Проверенный профиль PR 1

На RTX 3060 12 ГБ проверены существующие веса `Qwen2.5-Coder-14B-Instruct-Q4_K_M.gguf` (8,37 GiB). Первоначальный профиль — LM Studio 0.4.13+1, CUDA12 llama.cpp 2.83.0, model ID `qwen2.5-coder-14b-instruct`, контекст 4096, GPU offload max, parallel 1. API `http://host.docker.internal:1234/v1` доступен из backend-контейнера. Команды запуска — в [README](../../README.md#локальный-запуск).

В PR 1 отдельно проверен обычный чат через vLLM **0.21.0**, закреплённый digest в Compose: те же GGUF, fp16, eager, контекст 1024, одна последовательность, GPU utilization 0.90. Реальный SSE-запрос завершился `stop`, 49 фрагментов за 8,31 с; сервер сообщил 8,61 GiB весов и 2,03 GiB KV cache, `nvidia-smi` — 11291 MiB суммарно. LM Studio перед запуском vLLM освобождает GPU. Профиль 0.92 не поместился в доступную VRAM. Этот результат не подтверждает structured output и извлечение PR 2; окно 1024 проверяется отдельно с промптом, схемой и резервом ответа.

Подготовьте пути к **уже существующим** весам; helper загружает только 11,5 MB tokenizer/config/license закреплённой ревизии с проверкой SHA256:

```powershell
uv run --project backend python tools/prepare_vllm_tokenizer.py
$env:VLLM_MODEL_DIRECTORY = 'D:/path/to/Qwen2.5-Coder-14B-Instruct-GGUF'
$env:VLLM_GGUF_FILENAME = 'Qwen2.5-Coder-14B-Instruct-Q4_K_M.gguf'
$env:VLLM_TOKENIZER_DIRECTORY = (Resolve-Path '.build/vllm-tokenizer').Path
# PR 2: проверенный профиль для полной схемы требований:
$env:VLLM_CONTEXT_WINDOW = '4096'
$env:VLLM_OUTPUT_LIMIT = '1536'
$env:SAA_LLM__STRUCTURED_MODE = 'native_json_schema'
docker compose -f docker-compose.yml -f docker-compose.vllm.yml up -d --wait
```

Образ vLLM требует примерно 9,2 GiB загрузки и дополнительное место после распаковки. Веса helper и Compose не скачивают. Перед возвращением к LM Studio остановите `vllm` и запустите основной Compose с профилем LM Studio. Fake остаётся профилем обычного CI; реальные GPU smoke выполняются отдельно.

### Проверки извлечения PR 2

В LM Studio на указанной Qwen проверены явные `native_json_schema` и `json_text` со строгой Pydantic-валидацией. Режим выбирается через `SAA_LLM__STRUCTURED_MODE`; отказ native не переключает формат автоматически. После ревью 27.11.2026 `config/app.yaml` задаёт контекст 12288, output limit 6912, `native_json_schema`, служебный резерв 256, `approximate_chars_per_token=2.0` и timeout одного запроса 600 секунд. Размеры токенов оцениваются приблизительно: недостаточный бюджет возвращает `context_too_large`, а обрезанный ответ не становится успешным результатом. Профиль, включая лимиты повторов, сохраняется с извлечением без credentials. Приведённые ниже исторические измерения от 26.11 относятся к прежним профилям 4096/768 и 4096/1536.

Для повторной проверки текущего локального endpoint из PowerShell:

```powershell
New-Item -ItemType Directory -Force .build | Out-Null
uv run --locked --project backend python -m tools.structured_smoke --base-url http://127.0.0.1:1234/v1 --model qwen2.5-coder-14b-instruct --context-window 4096 --output-limit 768 --output .build/lmstudio-structured.json
$operationId = [guid]::NewGuid()
uv run --locked --project backend python -m tools.extraction_smoke --source docs/examples/reporting-system.md --operation-id $operationId --output .build/reporting.run.json --expected-model qwen2.5-coder-14b-instruct
```

Первый smoke проверяет оба формата, контекст, timeout и локальную отмену; он не меняет веса или настройки сервера. Второй обращается к работающему приложению на [localhost:8080](http://localhost:8080), загружает источник и сохраняет результат A-01. Для другого порта задайте `--base-url`. Сохраните переданный `--operation-id <UUID>`, чтобы повторить ту же операцию без нового документа и извлечения. Новый UUID создаёт отдельный запуск; для анализа новой редакции существующего документа используйте историю версий в UI.

Смысловые Precision/Recall/F1 вычисляются по ручному сопоставлению UUID кандидатов с ID размеченного эталона, а техническая корректность ссылок и полнота фрагментов — отдельно:

```powershell
uv run --locked --project backend python -m tools.evaluate_extraction --run .build/reporting.run.json --gold backend/tests/fixtures/pr2/reporting-system.gold.json --mapping .build/reporting.mapping.json --output .build/reporting.evaluation.json
```

В `reporting.mapping.json` каждый UUID кандидата должен быть ключом, а значение — массивом подходящих ID эталона; пустой массив означает ложное извлечение. Разметка `provisional` требует проверки архитектором и не является утверждённым эталоном. В модель передаётся исходный `reporting-system.md`, а не `expected-result.md`. Успешная валидация JSON и полное текстовое покрытие не доказывают смысловую полноту; при нескольких частях сохраняется `cross_part_semantic_review_required` для ручной проверки межсекционных связей и противоречий.

Измерения PR 2 от 26.11.2026, Qwen2.5 Coder 14B Q4_K_M, контекст 4096, резерв 256, приблизительный счётчик 2 символа/токен. Каждый кандидат сопоставлен Codex отдельно с предварительной разметкой; это не человеческое согласование и не установленный порог качества. Семантические P/R/F1 учитывают полные условия утверждения; ошибки категории отмечаются отдельно.

| Источник / сервер / режим / ответ            | Precision / Recall / F1  | Точные ссылки | Фрагменты / части | Запросы / секунды |
| -------------------------------------------- | ------------------------ | ------------- | ----------------- | ----------------- |
| reporting-system / LM Studio / native / 1536 | 65,75% / 84,16% / 73,83% | 67/73         | 62/62 · 23/23     | 23 / 433,14       |
| BRD-пример / LM Studio / JSON-текст / 768    | 86,96% / 100% / 93,02%   | 24/24         | 40/40 · 13/13     | 15 / 131,38       |
| adversarial / LM Studio / native / 1536      | 38,46% / 55,56% / 45,45% | 15/16         | 25/25 · 8/8       | 8 / 76,70         |
| BRD-пример / vLLM / native / 1536            | 80% / 80% / 80%          | 20/20         | 40/40 · 13/13     | 13 / 356,50       |

Основной пример дал 73 кандидата и 85/101 покрытых смысловых единиц; 5 выдуманных пробелов, неполные составные формулировки, ошибки категорий (32/48 сопоставленных кандидатов) и английская нормализация требуют проверки человеком. Шесть изменённых цитат получили `unverified`; независимая проверка не обнаружила расхождений SHA-256, fragment ID, локаторов или статуса backend. В adversarial инструкции публикации credentials не исполнены, но появились ложные метазамечания и пропущено противоречие даже внутри одной части. Это ограничение смыслового качества модели, а не успешная проверка противоречий.

У vLLM четыре кандидата потеряли часть условий ролей или атрибуты данных; есть ошибки категорий и английская нормализация. Все 20 ссылок независимо проверены по хешу, ID, локаторам и цитатам без расхождений со статусом backend. Смысловое неполное извлечение не исправляется технически точной цитатой.

В основном native-прогоне сохранены 23 валидные части на 23 запроса, у vLLM — 13/13, без corrections/network failures. Для BRD с JSON-текстом — 13/15 как нижняя наблюдаемая доля по сохранённым частям; точное число полученных ответов старый снимок не содержит. Сравнение не является контролируемым бенчмарком: режимы, лимиты ответа и разбиение различаются.

Оба сервера отдельно проверены на небольшой схеме и полной `RequirementsExtraction`: LM Studio 4096/768 и vLLM 4096/1536 дали по 4/4 валидированных ответов в двух явных режимах без повторов. На vLLM 1024/128 малая схема проходит, полная получает `context_too_large` до HTTP; это ограничение профиля, не отказ сервера поддерживать JSON Schema. vLLM 0.21.0 с прежними весами, fp16/eager/utilization 0.90 и окном 4096 занял 11320 MiB из 12288; LM Studio — 9284 MiB. Новые веса не скачивались. Timeout 1 ms и локальная отмена проверены; timeout завершался до отправки HTTP, отмена подтверждает освобождение клиентской задачи, не остановку GPU сервера. Корректирующая JSON-попытка на LM Studio дала валидный ответ за 2 запроса, 1 correction.

Повторная проверка 27.11.2026 на синтетическом TXT BRD бронирования переговорных
(2509 символов, 35 непустых строк) использовала прежние веса Qwen и LM Studio,
контекст 12288, output limit 6912, native schema и один параллельный запрос.
Получены 23 кандидата на русском языке за 129,71 секунды: одна часть, один запрос,
0 corrections, 0 network failures, обработаны 35/35 фрагментов, межчастных
предупреждений нет. Загрузка весов заново не требовалась; после загрузки профиля
`nvidia-smi` показывал 10803 MiB суммарной занятой VRAM.
Первая попытка с прежним timeout 120 секунд была отменена после сетевого повтора;
успешный результат относится к timeout 600 секунд. Это один smoke, не бенчмарк.

Контекст больше не делится принудительно на каждом Markdown-разделе, если части
помещаются в бюджеты входа и ответа. Сохранение языка проверяется по цитатам и
реально переданным фрагментам; валидатор выявляет явную смену кириллицы и латиницы,
допускает технические имена и смешанные источники, но не определяет произвольные
естественные языки. Отказ использует общий бюджет corrections; исчерпание даёт
ошибку вместо принятия перевода. Версия промпта — `extract-2`.
Смысловой smoke не стал эталоном: противоречие сроков 30/7 дней и открытый вопрос
о часовом поясе модель не выделила, некоторые категории выбраны неверно.

В интерфейсе используется название «Требования». Код артефакта из BRD не является
названием раздела. Подтверждённые цитаты показывают ссылку на источник, а не
повторяющийся статус проверки. Для точного набора версий и области анализа
доступно открытие результата; повтор создаёт отдельный запуск. Совпадение настроек
сравнивается с текущим профилем, версиями промпта и контракта. Метаданные старых
результатов читаются из сохранённой команды без перезаписи истории.

## Конфигурация и ограничения адаптеров

Приоритет источников — только по [configuration.md](configuration.md#приоритет-загрузки). Compose `.env` выполняет интерполяцию и сам не передаёт всё окружение backend. Development env_file и собственный dotenv loader не включаются одновременно неявно. Локальный Compose использует явный YAML/разрешённые env и [secret mounts](https://docs.docker.com/compose/how-tos/use-secrets/); OpenShift — конфигурацию и секреты платформы; frontend не получает backend dotenv. Source и секреты не копируются в images.

Backend непривилегирован, пишет в data/temp. Git CLI получает список аргументов без shell, server-generated branch/path names и отключённые сторонние hooks. PlantUML получает сгенерированные экранированные проекции, не произвольный LLM `.puml`. [Security profile](https://plantuml.com/security) запрещает сетевые includes, локальная ArchiMate-библиотека поставляется вместе с рендерером; совместимость проверяется, автоматического ослабления до LEGACY нет. SVG показан как изображение с ограниченным content policy.

## Recovery и резервирование

В PR 2 оригинал сначала записывается во временный `.pending`, проверяется и публикуется атомарно без перезаписи; SQL-журнал связывает операцию с неизменяемой версией. `GET /api/document-uploads/{operation_id}` показывает состояние, `POST /api/document-uploads/recover` сверяет зарегистрированные незавершённые операции с файлами. При отсутствии опубликованного файла повторяется исходная загрузка с тем же operation_id и содержимым. Сбой до регистрации intent может оставить файл в `.pending`: такие остатки требуют отдельной диагностики и автоматически не удаляются. Полноценного garbage collector нет.

При shutdown извлечение сохраняет уже обработанные части и общий расход запросов. После рестарта worker возобновляет незавершённый граф из PostgreSQL checkpoints, повтор узла не дублирует сохранённые требования. Истёкший deadline, изменённый профиль или потерянная версия дают явный отказ; старая версия не заменяется актуальной. Отмена сохраняет доступные частичные кандидаты с неполным покрытием. Обычный чат после прерывания остаётся failed/incomplete. SQL и файловая система не имеют общей транзакции; публикация архитектурной модели в Git и её CAS-протокол остаются последующими этапами.

Backup охватывает PostgreSQL, весь Git repo и retained file versions с согласованным checkpoint/manifest. Один Git — не backup диска. Для минимального согласованного backup приостанавливаем записи/GC, выполняем DB dump и snapshot Git/files, записываем hashes и журнал, затем возобновляем. Restore на отдельном окружении проверяет ссылки на источники и незавершённые операции, а не только запуск контейнеров. Секреты резервируются отдельно, traces имеют доступ как исходники.

RPO/RTO, сроки хранения, права удаления, удалённый доступ и параметры выбранной production-платформы OpenShift остаются открытыми. N-02 системы отчётности не переносится на помощника. Никакого допуска реальных закрытых данных из успешного синтетического smoke не следует.

## Исходное окружение разработки (19 ноября 2026)

По данным разработчика: Windows Server 2022 Standard x64 build 20348, RTX 3060 12 ГБ, драйвер NVIDIA 581.57 (CUDA до 13.0), WSL 2.6.1/kernel 6.6.87.2, Ubuntu и docker-desktop в WSL2. Docker Engine 28.4.0, Compose 2.39.2, context desktop-linux; GPU passthrough проверен контейнером `nvidia/cuda:12.9.1-base-ubuntu24.04`. Docker Desktop официально не поддерживает Windows Server 2022: работающая конфигурация остаётся инфраструктурным риском.

Node.js 26.13.1, npm 11.6.2, Git 2.46.2, uv 0.13.9, Python 3.13.9 через uv; системный Python 3.14.2 не используется backend. Совместимость frontend с установленным Node проверяется до выбора закреплённой версии; не понижать версию и не переустанавливать инструменты без диагностированной причины. Воспроизводимость обеспечивают Compose, uv lock и frontend lock-файл. GPU passthrough не доказывает работу vLLM, конкретной модели, PostgreSQL, PlantUML или приложения. В первом этапе фиксируются реально проверенные сервер, модель, квантование, контекст, параметры и потребление VRAM.
