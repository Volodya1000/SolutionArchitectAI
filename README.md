# SolutionArchitectAI

Для первой установки без среды разработки: [НАЧНИТЕ-ЗДЕСЬ.md](НАЧНИТЕ-ЗДЕСЬ.md).

SolutionArchitectAI помогает архитектору вести задачу от разбора BRD до проверяемого решения: уточнять требования, обсуждать варианты, видеть изменения модели и возвращаться к основаниям прежнего выбора.

[Демонстрация на шесть минут](docs/demo/README.md) показывает путь от двух версий BRD до исправленной схемы и ZIP. В комплекте есть [слайды PDF](docs/demo/slides.pdf), [пять маршрутов](docs/demo/guide.html) и распакованный результат для проверки без сети.

**Уже в `main`.** Чаты, версии документов, извлечение/уточнение требований, обзор и область задачи, путь от BRD к предложению, память решений, эскизы, данные и взаимодействия. Явная команда публикует выбранную принятую версию в ветку задачи, включая прошлую при наличии нового черновика. [Предложения](docs/technical/architecture-proposals.md) · [Публикация](docs/technical/architecture-publication.md).

**Следующая цель — самостоятельное испытание.** [Десять заданий для Codex](docs/technical/pilot/README.md) ведут от чистой установки и собственного BRD до скачанного чернового комплекта. [Условия передачи](docs/technical/pilot/release.md) · [Единый roadmap: 23 этапа и критерии](docs/technical/pull-request-roadmap.md) · [Актуальный UX-реестр](docs/technical/mockup-parity.md) · [Автономный эталон #40](prototypes/desktop/README.md).

Готовые файлы для пересылки:

- [BRD MVP — PDF](docs/pdf/brd.pdf).
- [Пример системы — PDF](docs/pdf/example.pdf): входные требования, контекст, таблицы, диаграммы, решения и результаты проверок.
- [Ключевые технические решения — PDF](docs/pdf/technical-decisions.pdf): краткий обзор стека и архитектурных границ.
- [Приложение А.1 — PDF](docs/pdf/brd-input-guidelines.pdf): рекомендации к входящим BRD.
- [Приложение А.2 — PDF](docs/pdf/brd-template.pdf): эталонный Markdown-шаблон BRD.

[Редактирование LaTeX и сборка PDF](docs/PDF.md). PDF хранятся в репозитории вместе с исходными Markdown и LaTeX.

| Документ                                                                      | Для чего читать                                                                              |
| ----------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| [BRD MVP](docs/BRD.md)                                                        | Функции, ограничения, результаты и критерии приёмки                                          |
| [Приложение А.1](docs/brd-input-guidelines.md)                                | Рекомендации к входящим BRD                                                                  |
| [Приложение А.2](docs/templates/brd-template.md)                              | Самостоятельный эталонный Markdown-шаблон BRD                                                |
| [Принципы архитектуры](docs/architecture.md)                                  | Предложения по модели архитектуры, диаграммам и интеграциям                                  |
| [Техническое проектирование](docs/technical/README.md)                        | Планируемый стек, контракты агентов, конфигурация, развёртывание, качество и план реализации |
| [Ключевые технические решения](docs/technical/technical-decisions-summary.md) | Краткий технический обзор для архитектора и ведущих разработчиков                            |
| [Входной пример](docs/examples/reporting-system.md)                           | Полный синтетический BRD и корпоративный контекст                                            |
| [Ожидаемый результат](docs/examples/reporting-system/expected-result.md)      | Таблицы и диаграммы с русскими названиями, решения и проверки                                |
| [Согласование](docs/review.md)                                                | Открытые решения и порядок приёмки                                                           |

Для внешнего ревью предназначены пять PDF; изучать репозиторий не требуется. Markdown, JSON и LaTeX остаются редактируемыми исходниками. После согласования эталон используется для проверки MVP.

[JSON-модель примера](docs/examples/reporting-system/model.json) хранит общие объекты и дерево представлений; будущий интерфейс показывает диалог, проекции и изменения по этим объектам. [Техническая архитектура](docs/technical/README.md) описывает PostgreSQL/Git/files, агентов и локальные LLM.

Основная ветка приложения — `main`. PR предлагаются к ней; архитектурный репозиторий, которым будет управлять продукт, имеет собственную ветку `main`. Merge выполняет человек.

Python 3.13/uv/FastAPI и React/TypeScript/Vite используют согласованный [стек](docs/technical/README.md). LangGraph оркестрирует извлечение и уточнение требований и сохраняет checkpoints в PostgreSQL. Возможность встроенного редактирования на React Flow отложена до проверки спроса. Обмен с Archi требует отдельного эксперимента. Будущий production — Red Hat OpenShift; текущая поставка рассчитана на локальную работу одного пользователя.

## Локальный запуск

Из корня репозитория, без внешнего LLM API-ключа:

```powershell
docker compose up -d --build --wait
```

Откройте [приложение](http://localhost:8080) или [OpenAPI](http://localhost:8000/docs). Чистый checkout использует fake LLM. PostgreSQL, Git и файлы имеют отдельные volumes; `docker compose down` сохраняет их. Alembic выполняется отдельным сервисом до старта backend. Порты публикуются только на loopback, PlantUML — только во внутренней сети.

Адреса и порты можно изменить в `.env` по образцу `.env.example`: `COMPOSE_BIND_HOST` задаёт адрес публикации, `COMPOSE_BACKEND_PORT`, `COMPOSE_FRONTEND_PORT`, `COMPOSE_POSTGRES_PORT` и `COMPOSE_FAKE_LLM_PORT` — порты на компьютере. `SAA_SERVER__HOST` / `SAA_SERVER__PORT` задают listener backend внутри контейнера; для связи с nginx оставьте host `0.0.0.0`. Healthcheck и proxy автоматически используют выбранный порт backend. `COMPOSE_FRONTEND_LISTEN_PORT` меняет внутренний порт nginx. Без Compose backend запускается через `uv run --project backend python -m solution_architect_ai.di.server` и использует те же типизированные настройки `server` (YAML и env), с loopback по умолчанию.

Для LM Studio загрузите существующую модель и задайте профиль:

Если модель уже загружена с другим размером контекста, сначала выгрузите её
через LM Studio или `lms unload qwen2.5-coder-14b-instruct`.

```powershell
lms load qwen2.5-coder-14b-instruct --context-length 12288 --gpu max --parallel 1 --yes
$env:SAA_LLM__BASE_URL = 'http://host.docker.internal:1234/v1'
$env:SAA_LLM__MODEL = 'qwen2.5-coder-14b-instruct'
$env:SAA_LLM__STRUCTURED_MODE = 'native_json_schema'
$env:SAA_LLM__CONTEXT_WINDOW = '12288'
$env:SAA_LLM__OUTPUT_LIMIT = '6912'
docker compose up -d --wait
```

LM Studio должен обслуживать API на порту 1234. Этот адрес хоста проверен из контейнера. Для постоянного профиля скопируйте `.env.example` в `.env` и измените URL/model; секреты не передаются frontend. Подробности vLLM и проверенных профилей — в [deployment](docs/technical/deployment.md#локальные-модели).

Для повторного fake-запуска задайте `SAA_LLM__BASE_URL=http://fake-llm:8000/v1` и `SAA_LLM__MODEL=fake-chat`. Fake понимает синтетические команды `[error]`, `[empty]`, `[truncated]`, `[disconnect]`, `[slow]` для проверки ошибок и отмены.

## Документы и реестр A-01

На главной странице откройте обзор задачи. Если BRD ещё не загружен, перейдите
из обзора в «Документы». После анализа карточка блокирующего вопроса ведёт
к форме ответа. Вернувшись в обзор, вы увидите следующий шаг для выбранного
анализа. Сохранённые чаты и создание нового чата доступны в «Обсуждениях».

Просмотр двух представлений модели, переименование общего компонента и сравнение
исторических схем в чате доступны в [демонстрации этапа 5](docs/technical/architecture-diagrams.md).
Она выполняется на чистом Compose без настоящей LLM и не меняет документарный BRD.
Мутирующий браузерный сценарий этапа 5 запускается через изолированный
`uv run --locked --project backend python -m tools.quality e2e`.
При прямом `pnpm test:e2e` он пропускается без `STAGE5_DISPOSABLE_RUNTIME=1`;
этот флаг разрешён только для отдельно подготовленного одноразового runtime.

1. Откройте «Документы» и загрузите BRD размером до **20 MiB**. Документы доступны независимо от чатов.
2. В истории версий отметьте конкретные редакции для анализа, при необходимости задайте область и нажмите «Извлечь требования».
3. В «A-01 · Требования» доступны прогресс, отмена, ошибки, история запусков и фильтр категорий. Новое извлечение сохраняется отдельно от предыдущего.
4. Ссылка из требования открывает сохранённый фрагмент именно указанной версии. Для новой редакции используйте её загрузку в истории документа: совпадение имени не объединяет документы.

| Формат                | Поддержка и ограничения                                                                                                                                                                                        |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| TXT, Markdown         | UTF-8, включая BOM; сохраняются строки, разделы и фрагменты                                                                                                                                                    |
| PDF с текстовым слоем | Постраничный текст; таблицы и порядок чтения требуют ручной проверки по оригиналу. Страницы без текста отмечаются; полностью сканированный PDF отклоняется                                                     |
| DOCX                  | Текст и таблицы основного содержимого, включая вложенные таблицы; неподдерживаемые элементы, например tracked changes, текстовые блоки, изображения, поля, сноски и непустые колонтитулы, вызывают явный отказ |

Оригинал, SHA-256 и результат разбора сохраняются. Ошибка разбора не удаляет загруженный оригинал; отсутствие или повреждение старой версии показывается как ошибка воспроизводимости. Неподтверждённые цитаты не получают статус проверенного источника. Все требования остаются кандидатами для проверки человеком: технически корректная ссылка не подтверждает смысл утверждения.

Полное покрытие текста означает обработку всех выбранных фрагментов. Предупреждение `cross_part_semantic_review_required` отдельно требует проверки связей и противоречий между частями; полнота смыслового извлечения этим не гарантируется. Предупреждения парсера и неполное покрытие отображаются в результате.

Режим structured output задаётся явно: `json_text` со строгой Pydantic-валидацией либо `native_json_schema`; скрытого переключения формата нет. Настройки по умолчанию — контекст 4096, ответ 768, служебный резерв 256 и приблизительный подсчёт по 2 символа на токен. Бюджеты и режим меняются через профиль. Команды capability smoke, сквозного извлечения и оценки — в [инструкции развёртывания](docs/technical/deployment.md#проверки-извлечения-pr-2).

## Проверки разработки

Frontend использует Node 26.13.1 и pnpm 12.21.0, backend — Python 3.13.9 и uv 0.13.9. Установка: `pnpm.cmd --dir frontend install --frozen-lockfile`, `uv sync --locked --project backend`. Список обязательных gates и точные команды находятся в [workflow](.github/workflows/quality.yml); существующая PDF-сборка сохранена.

Git commit и push выполняют только обычные Git-операции. Обязательных hooks нет;
контроль перед merge выполняет GitHub Actions. `setup` добровольно устанавливает
зависимости и repository tools, без hooks и браузеров.

```sh
uv run --locked --project backend python -m tools.quality backend-static
uv run --locked --project backend python -m tools.quality backend-unit
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/unit/test_architecture_model_v11.py
pnpm --dir frontend exec vitest run src/features/chat/chat.test.tsx
```

SDK/HTTP adapter tests без БД находятся в `backend/tests/adapters`, настоящие
Git-тесты без PostgreSQL — в `backend/tests/infrastructure`. Для них достаточно
адресного pytest без запуска Compose:

```powershell
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/adapters backend/tests/infrastructure --disable-socket --allow-unix-socket
```

Адресные тесты не измеряют покрытие всего проекта. Независимые команды:
`backend-integration`, `frontend-static`, `frontend-unit`, `frontend-build`,
`repository-static`, `quality-probes`, `contracts`, `security`, `e2e`, `runtime-smoke`.
`backend-integration --reuse` добровольно сохраняет выделенный PostgreSQL/fake-стенд
этого checkout; `integration-stop` удаляет только его контейнеры и volumes.
`full` остаётся добровольной комплексной проверкой с прежними порогами покрытия;
`fast` — совместимый добровольный набор быстрых проверок.

После обновления существующего checkout проверьте старые hooks:
`uv run --locked --project backend python -m tools.remove_legacy_hooks`.
Для применения добавьте `--apply`. Команда учитывает общую Git-директорию worktrees,
удаляет только неизменённые проектные hooks и восстанавливает `.legacy` backup.
Пользовательский `core.hooksPath` требует ручного просмотра и не изменяется.
Миграция из любого доступного worktree проверяет общие hooks всех перечисленных
Git worktrees. Для другого checkout выполните обе команды из его корня:

```powershell
uv run --locked --project backend python -m tools.remove_legacy_hooks
uv run --locked --project backend python -m tools.remove_legacy_hooks --apply
```

В GitHub Settings → Branches / Rulesets для защищённой целевой ветки включите
Require status checks to pass before merging и выберите `verify` workflow
`Application quality` (GitHub Actions). Примените правило к `main` и другим веткам,
в которые разрешён merge цепочки PR. Успешный job сам по себе не включает защиту;
если API отвечает Forbidden, настройку проверяет владелец репозитория вручную.
Подробнее — [quality-and-testing](docs/technical/quality-and-testing.md#локальные-проверки-и-ci).

Адресные integration-тесты запускайте через выделенный runtime: он поднимает только
PostgreSQL и fake LLM на случайных loopback-портах, заново готовит тестовую БД и
сохраняет запрет внешних сетевых запросов. Обычный рабочий Compose не используется.
После `--` укажите один или несколько файлов/node ID; `-k` и `-m` выбирают группу.
Другие pytest-параметры здесь не принимаются, чтобы сохранить настройки изоляции.
Без выборки CI и локальная команда запускают весь integration suite.

```sh
uv run --locked --project backend python -m tools.quality backend-integration --reuse --workers 0 -- backend/tests/integration/test_architecture_scope.py
uv run --locked --project backend python -m tools.quality backend-integration --reuse --workers 0 -- backend/tests/integration/test_architecture_scope.py::test_two_tasks_same_workspace_have_independent_drafts_and_no_actor_leak
uv run --locked --project backend python -m tools.quality backend-integration --reuse -- backend/tests/integration/test_architecture_scope.py backend/tests/integration/test_architecture_requirement_identity.py
uv run --locked --project backend python -m tools.quality backend-integration --reuse -- -k 'architecture and not recovery'
```

В Windows PowerShell используйте те же команды в одну строку или перенос с backtick:

```powershell
uv run --locked --project backend python -m tools.quality `
  backend-integration --reuse --workers 0 -- `
  backend/tests/integration/test_architecture_scope.py
uv run --locked --project backend python -m tools.quality `
  backend-integration --reuse --workers 0 -- `
  'backend/tests/integration/test_architecture_scope.py::test_two_tasks_same_workspace_have_independent_drafts_and_no_actor_leak'
uv run --locked --project backend python -m tools.quality `
  backend-integration --reuse -- `
  backend/tests/integration/test_architecture_scope.py `
  backend/tests/integration/test_architecture_requirement_identity.py -k 'not recovery'
uv run --locked --project backend python -m tools.quality integration-stop
```

Покрытие по умолчанию выключено. `backend-unit --coverage` и
`backend-integration --coverage` каждый начинают самостоятельный свежий сбор в
`.build/backend.coverage`: данные прежних запусков не объединяются. Адресный сбор
отражает только выбранные сценарии. Команда `coverage` показывает последний сбор;
только `full` намеренно объединяет unit/integration в одном запуске. В CI отдельные
свежие артефакты объединяет `coverage-combine`; порог backend остаётся 90%.

Playwright: `$env:PLAYWRIGHT_CHANNEL='chrome'; pnpm.cmd --dir frontend test:e2e`
при работающем Compose с fake-профилем. При изменении опубликованных портов задайте
`SAA_APP_URL`. `uv run --locked --project backend python -m tools.runtime_smoke`
создаёт собственный временный fake-стенд, перезапускает backend/PostgreSQL и
проверяет отказ БД. Рабочий Compose-проект этот smoke не использует.

Обычный чат имеет неизменяемые терминальные статусы run, `incomplete` отдельно от статуса, UUID команды для идемпотентного запуска и монотонный sequence. SSE передаёт полные сохранённые снимки; reconnect не запускает LLM повторно. После прерывания процесса чат становится failed/incomplete и автоматически не повторяется. Извлечение требований возобновляется по PostgreSQL checkpoints с уже сохранёнными частями и общим бюджетом запросов; смена профиля модели или повреждение источника приводят к явному отказу. Закрытие вкладки не отменяет генерацию; кнопка остановки отправляет отдельную серверную команду. Backend подтверждает остановку локального потока, без гарантии прекращения вычислений внешнего сервера.

Тема применяется из локального сохранения до ответа API, затем используется настройка PostgreSQL; ручной выбор в текущем сеансе имеет приоритет. Light/Dark/System доступны в чатах, документах и требованиях. Диаграммы и дальнейшие этапы полного покрытия AC-18/AC-19 остаются в дорожной карте.
