# Качество кода и тестирование

[Навигация](README.md) · [План внедрения проверок](implementation-plan.md)

## Python: выбранный набор и разделение проверок

Базовый набор backend: Ruff, Mypy, Pylint, Bandit, import-linter, точечный WPS231 из wemake-python-styleguide и pytest. Эти проверки реализованы для первого рабочего чата. Ruff Formatter остаётся единственным форматтером Python. Целевая версия — Python 3.13.

Вызовы конструкторов Pydantic в Python проверяются с `init_typed = true`.
Проверяйте внешние данные моделью Pydantic или схемой Zod до обращения к полям.
Ruff `PLC0207` требует ограничить разбиение строки, если нужен только крайний фрагмент.
В TypeScript действуют `no-unsafe-type-assertion` и запрет утверждений типа для
объектных литералов. Для таблиц подписей явно указывайте тип ключей
и учитывайте унаследованные свойства объектов JavaScript. Pytest использует `importlib`,
чтобы одноимённые файлы разных наборов собирались вместе.
[Аудит контрактов и переноса сценариев](quality-contracts-audit.md) содержит исходные
дефекты, стоимость правил и сравнение сбора тестов.

### Локальные проверки и CI

Git commit и push не запускают линтеры, тесты, Docker или сборку. GitHub Actions —
обязательная проверка перед merge. `tools.quality setup` добровольно устанавливает
locked Python/frontend dependencies и repository tools; hooks и браузеры не устанавливает.
Для удаления старых проектных hooks используйте `python -m tools.remove_legacy_hooks`
(сначала preview, затем `--apply`). Общие hooks worktrees проверяются один раз;
неизменённые hooks с Python из зарегистрированного backend venv удаляются, `.legacy`
восстанавливается. Неизвестные/изменённые hooks, symlinks и `core.hooksPath` не трогаются.
Неизвестный путь к старому удалённому worktree требует ручной проверки владельцем.
Глобальные настройки и кэши не изменяются.

Runner декомпозирован: `backend-static`, `backend-unit`, `backend-integration`,
`frontend-static`, `frontend-unit`, `frontend-build`, `repository-static`,
`quality-probes`, `contracts`, `security`, `e2e`, `runtime-smoke`.
Backend static/unit не требуют frontend. Frontend static/unit не запускают backend.
PostgreSQL integration поднимает только PostgreSQL и fake LLM; E2E/smoke используют
отдельный полный Compose runtime. Режим `fast` сохранён как добровольный совместимый
набор; `full` выполняет все группы один раз. Никакой режим не является Git hook.

Во время разработки запускайте минимально достаточные проверки. Например:

```sh
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/unit/test_architecture_model_v11.py
uv run --locked --project backend ruff check --config backend/pyproject.toml backend/src/solution_architect_ai/domain
pnpm --dir frontend exec vitest run src/features/chat/chat.test.tsx
```

Адресные тесты и unit-команды не измеряют полное покрытие по умолчанию.
`backend-unit --coverage`, `backend-integration --coverage`, `frontend-unit --coverage`
и `full` включают CI coverage. Backend: branch coverage всего production-пакета,
включая неимпортированные исходники, совокупный порог 90%. Frontend: все production
`src/**/*.{ts,tsx}`, 80% строк/инструкций/функций и 70% ветвлений.
`pnpm test` сохраняет полное Vitest coverage. Отчёты — `.build/backend-coverage.*`
и `.build/frontend-coverage/`. Пороги не снижаются при адресном запуске.

Изолированный Compose project `saa-quality-*` использует отдельные volumes,
тестовую БД и свободные loopback-порты. `.env.quality` исключает локальный `.env`;
fake LLM обязателен, реальные платные запросы не выполняются. Логи сохраняются в
`.build/quality/`. Контейнеры/volumes удаляются при завершении. Chromium устанавливается
только для E2E; на Windows можно использовать установленный Edge или `PLAYWRIGHT_CHANNEL`.

Ruff ANN проверяет аннотации функций, Mypy strict охватывает `backend/src`, `backend/tests` и `tools` и запрещает явный `Any`. Явные локальные/модульные аннотации, атрибуты и `Final` проверяются также при ревью: Ruff/Mypy допускают вывод типов локальных переменных и не обещают запрет каждой неаннотированной записи. Отдельный сложный линтер ради этого не вводится. Для loop/with/unpacking имена можно объявить перед конструкцией; Enum members и локальные переменные comprehension сохраняют корректный синтаксис Python. Тестам разрешён assert; Pylint, проверки типов, сложности и остальные security rules охватывают их без полного отключения тестовых пакетов. Адресные исключения для fixtures/mock допустимы только с конкретным обоснованием. CLI-вывод в tools не считается ошибкой T201.

Application quality запускается для каждого PR, push в main и вручную, отменяя
устаревшие прогоны. Независимые jobs: backend static, backend unit, PostgreSQL
integration, frontend static/unit/build, repository/probes, contracts/security,
E2E/runtime smoke. Coverage job требует оба backend-артефакта с branch data,
объединяет переносимые относительные пути и применяет прежний порог 90%.
Итоговый `verify` с `if: always()` требует `success` каждого обязательного job;
пропуск, отмена и ошибка не считаются успехом. PDF workflow сохранён отдельно.
Назначать обязательным нужно application `verify`, а не условный PDF check.
30 ноября чтение main protection через API вернуло Forbidden; настройки защиты
не изменены и должны быть проверены владельцем репозитория.

CI кэширует uv по lockfile, pnpm store, Mypy, проверенные pinned repository binaries,
Playwright Chromium и BuildKit layers через GHA cache. Browser cache hit по-прежнему
устанавливает системные библиотеки, но не скачивает браузер заново. E2E и runtime
smoke используют один выделенный Compose project; готовые CI images не пересобираются.
Кэш pnpm/uv не означает совместное использование mutable venv/node_modules worktrees.
Repository archives из кэша проверяются по SHA256, закреплённым в исходниках; бинарники извлекаются только из проверенного архива.

Добровольное локальное переиспользование: `tools.quality backend-integration --reuse`.
Имя проекта/образов зависит от пути checkout; credentials хранятся только в ignored
`.build/quality/` с правами 600. Одновременное переиспользование одной БД отклоняется
через `active.lock`; после аварии сначала убедитесь, что прежний runner завершён,
затем удалите только эту lock-директорию. Template БД пересоздаётся и миграции выполняются при каждом запуске,
каждый тест клонирует чистый template один раз и удаляет свою БД, сохраняя настоящие
транзакции. Для остановки только своего retained-стенда: `tools.quality integration-stop`.
Без `--reuse` контейнеры/volumes удаляются; Docker images сохраняются для кэша.

PostgreSQL suite использует два pytest-xdist workers по умолчанию.
`backend-integration --workers 0` запускает последовательно, `--workers 4` — с четырьмя.
На одном облачном компьютере frozen suite из 423 сценариев прошла при 0/2/4 workers:
426,48 / 258,64 / 244,78 с wall time. Четыре workers экономят только 5,4% относительно
двух, увеличивая CPU с 281,86 до 397,28 CPU-секунд и peak process-tree RSS
с 959 до 1576 MiB. Выбраны два; последовательный повтор снимается отдельно для
оценки прогрева. После всех трёх запусков чужих/оставшихся тестовых БД не обнаружено.
Первый xdist experiment выявил случайный UUID в parametrization: он заменён стабильным
несуществующим task ID, без ослабления HTTP 404 assertion.

| Инструмент                                                                             | Назначение и граница с другими проверками                                                                                                                                                                                                                                                                                                                    |
| -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [Ruff](https://docs.astral.sh/ruff/rules/)                                             | Основной линтер: ошибки имён/импортов, async, распространённые дефекты, согласованный стиль. `ruff format` форматирует код; Flake8/Pylint не форматируют повторно. Семейства `PL` и `S` включаются лишь для правил, не дублирующих выбранные Pylint/Bandit diagnostics.                                                                                      |
| [Mypy](https://mypy.readthedocs.io/en/stable/config_file.html)                         | Единственная обязательная статическая проверка типов: строгий профиль для Domain/Application и типизированных границ адаптеров. Pyright рассмотрен как альтернатива, но не входит в выбранный набор и CI.                                                                                                                                                    |
| [Pylint](https://pylint.readthedocs.io/en/stable/user_guide/configuration/index.html)  | Дополнительный inference и межмодульная диагностика, например некорректные атрибуты/вызовы и обоснованные design warnings. Дубли Ruff/форматтера и слишком шумные соглашения отключаются адресно, с тестом на полезный сигнал.                                                                                                                               |
| [Bandit](https://bandit.readthedocs.io/en/latest/config.html)                          | Отдельный AST-анализ security: проверяются содержательные B-правила, которых нет в активном Ruff S, и контекстные предупреждения. Пересекающиеся S/B правила оставляются в одном источнике; полный запуск Bandit как выбранного инструмента выполняется по исходникам с точечными `skip` и обоснованными `# nosec`, а не откладывается до появления дефекта. |
| [import-linter](https://import-linter.readthedocs.io/en/stable/contract_types/)        | Контракты направлений импортов между пакетами; обычный линтинг импортов их не заменяет.                                                                                                                                                                                                                                                                      |
| [wemake-python-styleguide](https://wemake-python-styleguide.readthedocs.io/en/latest/) | Через Flake8 запускается только WPS231 для когнитивной сложности. Остальные WPS не включаются автоматически.                                                                                                                                                                                                                                                 |
| [pytest](https://docs.pytest.org/)                                                     | Unit и integration тесты поведения; статические проверки их не заменяют.                                                                                                                                                                                                                                                                                     |

Конфигурация начинается с минимальных выбранных диагностик и примеров срабатывания. Перед закреплением правил сравниваются сообщения Ruff, Pylint и Bandit на одном коде; дубли убираются в одном инструменте, а не глобальными отключениями. Pylint и Bandit остаются обязательными отдельными запусками. Mypy, Pylint, Bandit и WPS231 проверяют разные свойства. AST-анализ не доказывает безопасность выполнения промптов; полномочия агентов проверяются поведением.

На 12 ноября 2026 года PyPI показывает версии Mypy 2.4.1, Pylint 4.1.3, Bandit 1.9.4, wemake-python-styleguide 1.8.1 и Flake8 7.5.0. Их `Requires-Python` допускают 3.13; Mypy, Pylint, Bandit и wemake также заявляют классификатор 3.13. Это проверка метаданных, а не совместного запуска на будущем backend. [Mypy](https://pypi.org/pypi/mypy/json), [Pylint](https://pypi.org/pypi/pylint/json), [Bandit](https://pypi.org/pypi/bandit/json), [wemake](https://pypi.org/pypi/wemake-python-styleguide/json), [Flake8](https://pypi.org/pypi/flake8/json). При реализации фиксируются совместимые версии и выполняется реальный совместный запуск на Python 3.13.

Для Mypy задаются `python_version = "3.13"`, строгий профиль значимых пакетов и явные типы на входах/выходах. Pydantic v2 может требовать официального `pydantic.mypy` plugin для точной проверки конструкторов; необходимость проверяется на коде. SQLAlchemy 2.x использует собственные типизированные `Mapped`/`mapped_column`, без старого SQLAlchemy mypy plugin. Async-порты должны точно указывать awaitable/result и жизненный цикл. Внешние типы LangChain/LangGraph и Dishka проверяются на выбранных версиях; неточный `Any` локализуется адаптерами и узкими stubs, не отключением проверки целых пакетов. Успешную типизацию будущего приложения нельзя утверждать до запуска Mypy на его коде.

## Границы тестов после PR 26

Быстрый Python job включает `tests/unit`, `tests/adapters` и выбранные quality probes.
`adapters` содержит SDK transport и проверки входов собранного HTTP-приложения без
lifespan, PostgreSQL и внешних процессов. `tests/integration` владеет PostgreSQL
fixtures; `tests/infrastructure` проверяет настоящий Git без этих fixtures. Полная
integration-команда включает обе директории один раз, поэтому Git CAS остаётся в CI.
Ручного списка исключений `FAST_ADAPTER_TESTS` больше нет. Некоторые прежние
FileStorage/codec/parser tests остаются в `unit`: категория определяется зависимостью
и проверяемой гарантией, а не названием директории.

Адресные примеры (без общего покрытия):

```sh
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/unit/test_analysis_requirement_mapping.py backend/tests/unit/test_clarification_requirement_updates.py --disable-socket
uv run --locked --project backend pytest -c backend/pyproject.toml backend/tests/adapters backend/tests/infrastructure --disable-socket --allow-unix-socket
uv run --locked --project backend python -m tools.quality backend-integration --reuse --workers 0 -- backend/tests/integration/test_architecture_requirement_identity.py
```

Сборка analysis snapshot — чистая Application-функция; назначение ответов требованиям
вынесено из SQL queries в `requirements_with_decisions`. Комбинации категорий,
аннотаций evidence, целевых требований и проверки полей SourcePin выполняются без БД.
Для категории и порядка требований сохранены репрезентативные persistence-сценарии,
включая чтение исторической ревизии через API и новую SQL-сессию. Проверки оригинальных
файлов, SQL retention constraints, migrations, locks, конкурентного доступа,
checkpoints, Git CAS, Operation Journal и аварийного восстановления остаются реальными.

Collection до/после PR 27 на базе завершённого PR 26: 1119 / 1149 Python-сценариев,
включая один Windows-only skip на Linux. Основная категория показывает проверяемую
границу; зависимость от PostgreSQL считается отдельно, в том числе для HTTP/recovery.

| Основная категория Python | До | После |
| --- | ---: | ---: |
| Pure domain unit | 106 | 106 |
| Application unit/component | 259 | 296 |
| Adapter без внешних процессов | 201 | 201 |
| PostgreSQL integration | 222 | 220 |
| Git/FileStorage integration | 40 | 40 |
| Cross-system recovery | 22 | 22 |
| HTTP integration | 178 | 172 |
| Quality probes, отдельно от продуктовых категорий | 91 | 92 |

Фактически PostgreSQL требовался 423 сценариям, теперь — 387: 17 сценариев получили
более дешёвую проверку (8 бизнес-комбинаций и 9 ошибок HTTP-ввода), а 19 Git-сценариев
освобождены от ненужной БД. Новые матрицы содержат 37 быстрых сценариев. Fast job:
644 / 691 collected; infrastructure job: 423 / 406; дополнительные quality probes:
52 / 52. Frontend сохраняет 130 Vitest и 35 Playwright-сценариев.
Результаты сопоставимых замеров, CI и адресных mutation experiments приведены в PR;
пороги покрытия не меняются. Самые дорогие оставшиеся группы — worker job isolation,
publication crash/recovery и analysis snapshot: их внешние гарантии не заменяются mocks.

### Необязательный backlog после PR 27

Инициатива Developer Experience, CI и архитектуры тестов завершена. Пункты ниже
не блокируют merge и не являются следующим этапом roadmap. Прежняя цель трёх
минут не требует новых изменений или повторных benchmark-прогонов.

- При предметном изменении completion/revision/applicability отдельно оценить
  оставшиеся чистые решения в persistence и достаточные Application-тесты.
- При изменении импорта анализа сократить повторную подготовку данных в analysis
  snapshot tests, сохранив проверки исторических ревизий, API и транзакций.
- Возвращаться к стоимости worker isolation, publication crash/recovery и acceptance
  только при конкретной проблеме разработки. Сохранять реальные PostgreSQL, Git,
  FileStorage, process crashes, CAS, checkpoints и Operation Journal; не переносить
  эти гарантии в mocks ради времени CI.

Каждый пункт требует отдельного небольшого объёма работ; реализация сейчас не
начинается. Основной приоритет — функциональность следующего этапа roadmap.

## Предлагаемый строгий профиль Ruff

Выбираем стабильные правила явно, а не `ALL`; точный список закрепляется и проверяется на каркасе.

| Категория                          | Планируемые правила                        | Польза                                                                                                             |
| ---------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ |
| Ошибки и неиспользуемый код        | F, E4/E7/E9, B, UP, I                      | Неизвестные имена, импорты, опасные конструкции, современный синтаксис и порядок импортов                          |
| Надёжность                         | ASYNC, BLE, A, C4, SIM, PIE, RET, RUF, PGH | Async-ошибки, слишком широкие except, затенение builtins, избыточные конструкции и неконтролируемые suppressions   |
| Предметные ошибки                  | DTZ, G, LOG, T20, ARG, PT                  | Часовые пояса, корректное логирование, отсутствие print в runtime, забытые параметры и понятные pytest-конструкции |
| Безопасность                       | Выбранные S без дублей Bandit B            | Быстрые security-диагностики в основном линтере; дополнительные B проверяет Bandit                                 |
| Размер и цикломатическая сложность | C901, PLR0912, PLR0913, PLR0915            | Сложность ветвления, число веток/параметров/операторов                                                             |

Начальные рекомендации: C901 ≤ 10, число веток ≤ 12, параметров ≤ 6, операторов ≤ 50; это внутренние пороги ревью, не требование бизнес-предметной области.
Логическую читаемость проверяют также вложенность, состав булевых условий и разделение ответственности при ревью.
Ruff C901 измеряет McCabe, а PLR0912 — число веток: ни одно из них не является cognitive complexity.
Для неё рекомендуем Flake8 + wemake только с allowlist WPS231 и `max-cognitive-score=12`, согласно [описанию](https://wemake-python-styleguide.readthedocs.io/en/latest/pages/usage/violations/complexity.html) и [настройкам](https://wemake-python-styleguide.readthedocs.io/en/latest/pages/usage/configuration.html).
Flake8 в этом запуске не повторяет E/F/WPS-стили; WPS не является плагином Ruff. Дополнительный runner оправдан именно отсутствующей метрикой.
При внедрении проверяется поддерживаемый Python, совместимость Flake8/WPS и фактическое срабатывание WPS231; инструменты остаются только development-зависимостями.
Крупное булево выражение или неглубокая, но запутанная функция может пройти пороги: автоматические числа не заменяют человеческое ревью.

Docstring на каждый элемент, обязательные комментарии/копирайты и строгая форма имён ради формы не требуются: D/DOC/CPY не включаются автоматически.
Formatter-конфликтующие правила отступов/кавычек исключаются по документации Ruff, preview и unsafe auto-fix не запускаются автоматически.
В тестах разрешается assert; subprocess Git запускается списком аргументов без shell. Для пересекающихся subprocess-диагностик выбирается один источник предупреждений и узкое документированное подавление при необходимости.
Не отключаем всю категорию безопасности для infrastructure или всех тестов; подавление содержит код правила и конкретную причину.
Статический анализ не находит весь мёртвый код: F/ARG ловят часть проблем, невызванные публичные функции требуют ревью, а не ложного обещания полного обнаружения.

## Test level selection

1. Can a pure unit test verify the observable behavior reliably?
2. Otherwise, can an adapter/component test with controlled external boundaries do so?
3. Otherwise, use real PostgreSQL, Git or FileStorage for their actual contracts.
4. Use E2E only when a simpler level cannot reliably protect the behavior.

Business-rule boundary combinations belong at the cheapest trustworthy level.
Keep SQL, constraints, migrations, transactions, locking, CAS, durable history,
checkpointing and crash recovery on real resources. Do not duplicate production
algorithms in fakes, use SQLite for PostgreSQL semantics, or weaken assertions.

## Test quality and design

The [Khorikov notes](https://github.com/Volodya1000/unit-testing-principles-notes/tree/de613d951f73f017f92f93509957b3e82d6ca0e1)
were reviewed in full for PR #20. Optimize four properties together: regression
protection, resistance to refactoring, fast feedback and maintainability. Coverage
helps locate unexecuted branches; it cannot establish whether assertions would
notice an incorrect result. More tests or higher coverage are not success criteria.

Use clear Arrange-Act-Assert sections and the simplest public entry point that
exposes the behavior. One test owns one behavior or invariant, with as many
assertions and transitions as that guarantee needs. Name it after the outcome.
Keep meaningful scenario data and expected outcomes visible; share construction
and resource management only when that removes incidental complexity.

### Independent expectations and completeness

External contracts need literal expectations independent of the implementation.
`MessageRole.ASSISTANT` must serialize to `"assistant"`, not merely to `role.value`.
The frontend independently accepts `system`, `user`, `assistant` and rejects `bot`;
the existing OpenAPI drift check connects both sides of that contract.

A loop over whatever a model request happens to contain cannot prove completeness:

```python
# Weak: an empty or truncated collection passes.
for item in payload.requirements:
    assert item.normalized_text == expected[item.id]
```

Instead assert the exact expected cardinality, unique IDs and the independently
specified category/original/normalized tuple for each ID. Use different original
and normalized texts so accidental substitution is observable. Retain both input
orders. `test_pr20_requirement_context.py` exercises this at the LLM boundary,
including two requirements sharing one physical source fragment.

Exercise meaningful boundaries: equality as well as lower/higher sequences, empty
and duplicate collections, ordering, interrupted work, retries, cancellation and
idempotency. Identity assertions are appropriate for exception propagation or an
explicit ownership contract; value objects such as canonical paths require equality.

### Dependencies, persistence and isolation

Prefer real domain values and pure functions. Keep parsing, transformation and
error classification in fast tests. Do not mock SQLAlchemy session methods to
simulate a store: use real PostgreSQL and prepare corrupt persisted records when
that is the scenario. Read the result through a new session or public API, outside
the arrange/action transaction, so an identity map cannot conceal a missing write.

`test_persisted_data_classification.py` replaces five ORM session mocks while
preserving distinctions between corrupt stored data, invalid incoming DTOs and DB
unavailability. The existing transaction/error-mapping tests cover availability.
A corrupted status must leave its row/budget unchanged after rollback.

Each PostgreSQL integration case clones the migrated dedicated `_test` database
into a randomly named test database and drops only that database at teardown.
The guard rejects non-test templates. Production and browser-runtime databases are
never templates for cleanup. Create fixtures after this autouse boundary; close
connections before teardown. A worker restart within a test retains that test's
DB and all its real commits. Tests therefore keep independent concurrent sessions,
locks, cancellation and recovery semantics. Random names also avoid future worker
collisions; running every test concurrently in CI is not enabled or claimed.
The template must remain unused by application sessions; migrations seed it once.
The dedicated test role needs `CREATEDB` permission, as provided by the local
quality PostgreSQL container. Missing permissions fail setup rather than skipping
persistence checks.

Use controlled doubles at external boundaries (for example model HTTP transports).
Interaction counts are meaningful when they protect a real cost or side effect,
such as avoiding a repeated LLM call. They are not a reason to pin internal SQL
method calls or graph node names. Graph recovery tests assert completion, stable
requirement IDs, no duplicate results and no repeated completed generation after
closing/recreating resources. Internal checkpoint key sets and pending node names
are not that behavior. This does not promise arbitrary checkpoint compatibility
between application versions; any such migration needs a separate stored fixture.

### Assembled HTTP, streams and frontend behavior

Application HTTP tests must use `create_app()` without manually including routers.
Provide valid values for other required fields, invalidate only the target field,
and check the validation location and error type as well as HTTP status. A generic
422 for an empty body cannot prove that `subject` is required.

For SSE, drive an active snapshot, an unchanged sequence and a later terminal
snapshot. Assert the first frame, intervening heartbeats, no repeated snapshot,
delivery of the new frame and normal exhaustion. Control time/state explicitly;
no long sleeps or fragile elapsed-time assertions. Preserve existing concurrency,
lost-response replay and cancellation scenarios.

Frontend tests assert what users see, enter, submit, save and recover. Prefer roles,
accessible names, visibility, input values and enabled controls over CSS classes,
DOM ancestors or TanStack Query keys. The HTTP/SSE race test checks the public hook
result after a delayed older HTTP response. A real browser checks the subject
panel beside the composer through their screen bounds, rather than assuming that
shared DOM parents imply layout. The answer form has an accessible name for users
and semantic form submission tests, including stale-draft protection.

MSW models the HTTP boundary with explicit scenario responses. Its matching handler
accepts the server outcome specified by the test; it must not filter histories or
reimplement server eligibility. The real backend matching suite checks exact
version sets, history selection, configuration revisions and prior runs beyond the
first page. Paging fixture data or looking up a specified response by ID is transport
plumbing, not evidence that the backend algorithm works. Test fixtures/helpers are
excluded from production coverage; do not lower coverage floors to compensate.

### Automated boundaries and gates

Run only checks relevant to the change; Git operations do not require verification.
CI uses the independent runner groups. `full` remains voluntary and includes `fast`;
SDK adapters run in the unit group and are excluded from the PostgreSQL phase, and
fast quality probes are deselected from the remaining quality probes. Both SDK HTTP clients
use `trust_env=False` and controlled transports; the unused synchronous transport
fails explicitly if invoked. Tests run with pytest-socket network protection.
Developer proxy variables must not alter deterministic tests.

- Import-linter preserves architectural layers, test-module independence and the
  explicit `conftest` import ban. Its additional forbidden contract prevents product
  code from importing `backend.test_helpers` or `pytest`, including aliases.
- Ruff retains `PT`, including `PT012`. The runner additionally selects `SLF001`
  for tests/helpers only; no production-wide ignore is needed.
- `tools.check_sqlalchemy_mocks` rejects `Mock`, `MagicMock`, `AsyncMock` specs or
  spec sets referencing imported SQLAlchemy `Session`/`AsyncSession`, including
  import aliases, module-qualified names, instances and positional specs. This is
  deliberately a small AST check, not general data-flow analysis of dynamic Python.
  It permits real ORM imports and doubles for external adapters. There are no
  session-mock exemptions. Diagnostic inventory found five mocks, all removed;
  the check is now blocking. Its own examples are source strings, not real mocks.
- ESLint scopes Vitest `valid-expect`/`no-focused-tests` to Vitest tests, Testing
  Library side-effect/node-access rules to UI tests, and Playwright await/timeout/
  focus rules to E2E files. Node access started as warnings: eleven findings were
  reviewed and removed, with no remaining false positives, then promoted to errors.
  Product modules cannot import test support, MSW, Vitest or Testing Library.
  The existing frontend contract probes verify both allowed and forbidden examples.

Do not import one test module from another. Preserve explicit annotations throughout
Python tests/helpers/tools. Avoid arbitrary length limits, one-assert rules, blanket
mock/monkeypatch/SQLAlchemy/identity/loop bans or full snapshots of internal state.
The notes' stronger shorthand recommendations are design advice, not mechanical
requirements that override the project's concurrency and lifecycle guarantees.

### Regression experiments

For a regression, demonstrate RED for the faulty behavior and GREEN for the fix.
For insufficient assertions, apply a small reversible production mutation, run the
old and improved targeted tests separately, and restore the source in `finally`.
Keep exact mutations, commands and outcomes in the PR evidence. Also try harmless
value/DOM/checkpoint refactoring; behavioral tests should still pass. Do not commit
temporary defects, duplicate a complete mutation framework or present these probes
as a global mutation score. See [PR20 evidence](pr20-test-quality.md).

## Обязательные сценарии и связь с BRD

| Набор                      | Проверяемый результат                                                                                                                                                                                   |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| FR-06, AC-11               | Неверный JSON/duplicate key, неизвестная schema version и неверная ссылка через JSON/UI/LLM сохраняют последнюю корректную модель; есть место и причина ошибки                                          |
| FR-07, AC-12               | Black hole, miracle, изоляция, неверный тип/отношение и недостижимый поток обнаружены; законные источники/хранилища/получатели не дают ложных блокировок                                                |
| FR-02, AC-10               | Допущение создаёт обе связанные записи A-01/A-07; ответ обновляет обе; конфликт обязательного стандарта нельзя скрыть допущением                                                                        |
| FR-09–FR-10, AC-09/13      | Формальная ошибка не отменяется judge; «не проверено» не равно «пройдено»; смена правила HTTP→HTTPS блокирует повторное утверждение                                                                     |
| Формализация правил        | Привязка к валидатору проверяет типы параметров и применимость; неизвестный вид/неподтверждённая формализация не исполняются и не объявляются успешной проверкой                                        |
| FR-11, AC-17               | Принятие diff сохраняет версию черновика. Отдельная публикация в task branch возвращает SHA, включая повтор после сбоя. Итоговый approval ссылается на точный hash/tree, merge выполняет человек |
| Изменения и восстановление | Устаревший proposal конфликтует; восстановление сохраняет историю и требует актуальных проверок; подтверждённое решение не исчезает при новой генерации                                                 |
| FR-08, AC-16               | Из принятой модели формируются A-01–A-07, .puml/SVG; повтор без LLM сохраняет объекты, связи, классификацию и направления                                                                               |
| Отрицательные примеры      | Все строки [verification-scenarios.md](../verification-scenarios.md): SLA/хранение/диапазон, SEC-05–SEC-08, история Git                                                                                 |

SEC-05–SEC-08 проверяются как правила модели проектируемой системы, без реализации корпоративного 2FA, прокси или доставки отчёта в самом помощнике.
Отдельно integration проверяет приоритеты настроек/маскирование, lifecycle Dishka и ошибки рендеринга; unit не должен доказывать работу библиотек их подменами.
Сравнение эталона смысловое: выделенные системы/потоки/основания, а не дословная строка LLM и пиксельные координаты SVG.
Coverage помогает искать непроверенные ветви, но ни процент, ни количество тестов не заменяют покрытие критичных сценариев.
Прицельные мутации правила/ссылки полезны для оценки чувствительности теста; полный mutation testing не обязателен в каждом PR.

## LLM без обязательного внешнего API

Обычный CI использует fake LLM-порт с валидными/невалидными JSON, отказом, обрезкой, timeout, 429 и поздним ответом.
Integration адаптера `ChatOpenAI`/`StructuredOutputGenerator` использует локальный OpenAI-совместимый HTTP-stub для сетевых ошибок, capability mismatch и проверки числа попыток.
Внешняя сеть по умолчанию запрещена тестовой политикой; отсутствие ключа не превращает обязательный тест в молчаливый skip.
Тесты prompt builder проверяют наличие обязательных источников/решений и соблюдение бюджета, а не полную строку инструкций.
Fake judge проверяет формат/переходы, но не доказывает смысловое качество модели.

Реальные модели проверяются отдельным явно запускаемым eval с лимитами токенов/времени и зафиксированной синтетикой.
По AC-14/AC-15 набор до испытаний размечается архитектором: ≥20 сценариев, ≥100 обязательных объектов/связей, ≥20 формальных и ≥20 смысловых дефектов, ≥20 корректных контролей.
Фиксируются редакция набора/источников, модели, инструкции, параметры, результаты, числители и знаменатели; соответствие замечания дефекту проверяет человек.
Все внесённые формальные дефекты обязаны выявляться детерминированно; законные случаи не дают блокировок, нарушение всегда блокирует согласование.
Полнота генерации, доля элементов с основанием, число необоснованных предложений, полнота диагностики и доля ложных замечаний измеряются раздельно для формального и смыслового этапа.
При нулевом знаменателе показатель не объявляется успешным. Числовые цели LLM-генерации/смыслового ревью остаются открытыми до экспериментов.
Ручной пример — часть набора, а не доказательство качества будущего продукта; результаты fake-тестов не выдаются за результаты этих evals.

## Frontend

Для shadcn/ui + Tailwind CSS и assistant-ui проверяется работа в текущем SPA. React Flow оценивается отдельно при пересмотре приоритета редактора. [Выбор библиотек](frontend-library-evaluation.md). Линтеры, форматирование, проверка типов и тестовые фреймворки выполняют разные задачи.

| Проверка                | Выбор и обоснование                                                                                                                                                                                                                                                                                                                                                                              |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Линтер                  | ESLint flat config, typescript-eslint recommendedTypeChecked, `eslint-plugin-react-hooks` и jsx-a11y: типовые async, Hooks и accessibility ошибки. React Hooks rules проверяют Rules of Hooks и зависимости Effects.                                                                                                                                                                             |
| Архитектурные границы   | [eslint-plugin-boundaries](https://github.com/javierbrea/eslint-plugin-boundaries) проверяет разрешённые зависимости `app → pages → features → shared`, запрет обратных импортов и обращений к внутренностям соседних features; [eslint-plugin-import-x](https://github.com/un-ts/eslint-plugin-import-x) с `import-x/no-cycle` проверяет циклы. Правила пересекающихся импортов не дублируются. |
| React Fast Refresh      | [eslint-plugin-react-refresh](https://github.com/ArnaudBarre/eslint-plugin-react-refresh) с конфигурацией для Vite защищает границы экспорта React-компонентов при HMR.                                                                                                                                                                                                                          |
| Сложность и вложенность | Встроенные правила ESLint `complexity: ["error", {"max": 10}]` (цикломатическая сложность) и `max-depth: ["error", {"max": 3}]` (вложенность блоков); `max-nested-callbacks: ["error", {"max": 3}]` для callback-пирамид. Они измеряют разные свойства, не когнитивную сложность и не вложенность JSX.                                                                                           |
| Formatter               | Prettier отдельно: автоматически форматирует TypeScript/TSX, JSON, CSS и другие поддерживаемые файлы, обеспечивая единый стиль; он не выполняет статический анализ. `eslint-config-prettier` отключает конфликтующие stylistic rules, см. [руководство](https://prettier.io/docs/integrating-with-linters)                                                                                       |
| Типы                    | TypeScript `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `noFallthroughCasesInSwitch`, `noImplicitOverride` и отдельный `tsc --noEmit`: Vite build не заменяет typecheck                                                                                                                                                                                                   |
| Unit/component          | [Vitest](https://vitest.dev/guide/) + React Testing Library/user-event; jsdom для DOM-сценариев, MSW на границе HTTP                                                                                                                                                                                                                                                                             |
| E2E                     | Playwright для небольшого набора сквозных сценариев frontend↔backend↔Git с fake LLM; Cypress — альтернатива без явного преимущества здесь                                                                                                                                                                                                                                                        |

[Typed linting](https://typescript-eslint.io/getting-started/typed-linting/) дополняет компилятор; не запускаем все строгие stylistic rules сразу. В `tsconfig` одновременно включаются `strict: true`, `noUncheckedIndexedAccess: true`, `exactOptionalPropertyTypes: true`, `noFallthroughCasesInSwitch: true` и `noImplicitOverride: true`; настройки проверяются компиляцией и негативными типовыми примерами при создании frontend.

Архитектурные проверки охватывают `frontend/src` и TS path aliases: `shared` не импортирует `features/pages/app`, `features` не импортируют внутренние модули соседних features и верхние слои, `pages` не импортирует `app`; исключения допустимы только через явно согласованный публичный контракт. При появлении исходников проверяем минимум разрешённый импорт, запрещённый импорт и цикл; пустой `src` не считается доказательством работоспособности конфигурации. Для `complexity` и `max-depth` пороги применяются к написанному вручную TypeScript/TSX, без generated OpenAPI-кода; JSX-дерево упрощается декомпозицией компонентов и ревью, `max-depth` не измеряет JSX. Обоснованные исключения локальны и документируются, blanket-disable не допускается.
Component-тесты проверяют доступные роли, ввод, ошибку/повтор, dirty-state при обновлении и конфликт версии; не проверяют внутренние hooks/структуру state.
Это соответствует [принципам Testing Library](https://testing-library.com/docs/guiding-principles/).
E2E нужны, потому что одни component-тесты не проверят сохранение Git, скачивание артефакта и UI после рестарта.
В PR 5 проверяются просмотр диаграммы в чате и получение исходника/изображения с указанием вида и версии. В PR 6 проверяются review предметного diff, отклонение, принятие в черновик, конфликт версий и отдельная публикация по #24. В финальном сценарии согласование относится к точному Git head/tree и общему комплекту артефактов.
Добавляются клавиатурная навигация и адаптивный smoke; автоматический axe-анализ дополняет ручную проверку focus/screen reader.
Playwright использует [наблюдаемое поведение и auto-waiting](https://playwright.dev/docs/best-practices), без нестабильных CSS-классов, sleep и snapshot всей страницы ради отчёта.

## Правила и будущий CI

Небольшие файлы ориентировочно до 200 строк — повод для обсуждения SRP, а не жёсткий gate искусственного дробления.
SOLID применяется к реальным границам, KISS/YAGNI ограничивают число абстракций, DRY не превращает похожие, но разные правила в одну сложную функцию.
Понятные имена, явные ошибки, минимум глобального изменяемого состояния; комментарии объясняют причину, не пересказывают код.

| Когда                             | Будущие проверки                                                                                                                                                            |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Каждый PR с документацией         | Относительные ссылки, scope diff, `markdownlint-cli2` и `typos` с учётом русскоязычных текстов; существующая PDF-сборка сохраняется                                         |
| Каждый PR с backend               | Locked install, Ruff check/format check, Mypy, Pylint, Bandit, import-linter, WPS231, unit и локальные integration без внешних LLM                                          |
| Каждый PR с frontend              | `pnpm install --frozen-lockfile`, ESLint (включая boundaries, import-x/no-cycle, React Refresh, complexity/depth), Prettier check, `tsc --noEmit`, Vitest, production build |
| При изменении GitHub Actions/YAML | `actionlint` для workflows и `yamllint` для YAML (с согласованным исключением конфликтующих требований форматирования)                                                      |
| При сквозных изменениях           | Короткий Playwright-набор с реальным backend/Git и fake LLM; артефакты ошибок                                                                                               |
| При появлении контейнеров         | Compose config/build, readiness и smoke с persistent volume; восстановление после рестарта                                                                                  |
| При изменении инструкций/моделей  | Отдельный запуск синтетических eval, comparison отчётов; без обязательного реального LLM-вызова каждого PR                                                                  |

Для frontend выбран pnpm 12: версия пакетного менеджера фиксируется точным `packageManager` в будущем `frontend/package.json`, `pnpm-lock.yaml` коммитится, `package-lock.json` для frontend не создаётся. Backend продолжает использовать uv. В отдельных Git worktree собственные `node_modules` и один воспроизводимый lockfile для каждой ветки; pnpm автоматически использует общее хранилище пакетов на подходящем диске. Глобальные настройки/пути кэша разработчика не меняются самим репозиторием. Сопоставить Node.js в CI и на рабочих станциях нужно на первом frontend-интеграционном smoke: локально проверена установка Node 26 и pnpm 12, но совместимость полного React-стека ещё не проверялась.

`markdownlint-cli2` проверяет формат Markdown, `typos` — английские имена/термины и опечатки с настроенными исключениями для русского корпуса; нельзя обещать полную русскую орфографию. `yamllint` проверяет YAML, а `actionlint` — семантику GitHub Actions. `typos` не блокирует PR из-за русскоязычного текста или технических идентификаторов, пока конфигурация исключений не проверена на текущих документах. Проверки работают на реальном наборе файлов, а не только на новых пустых примерах; существующий `.github/workflows/build-pdf.yml` сохраняется. GitHub Actions применяют минимальные `permissions`, фиксированные версии действий и `concurrency` с отменой устаревших PR-запусков, где это уместно.

Обновления зависимостей проходят те же проверки, проверку известных уязвимостей lock-файлов и ревью изменений API; новый линтер добавляется только ради конкретного пробела.
Правила import-linter ниже включаются в CI сразу после появления соответствующих пакетов; без фиктивных missing-module исключений.

## Архитектурные импорты

Тесты проверяет собственный контракт import-linter: `tools/test_import_contract.py`.
Он находит Python-файлы в репозитории и запрещает импорты тестовых модулей из других
файлов, включая хелперы и инструменты. Проверяются относительные импорты,
`TYPE_CHECKING`, имена `backend.tests`, `tests` и короткие имена модулей pytest.
Проверка файлов нужна дополнительно к графу пакетов: pytest собирает также каталоги
без `__init__.py`. Контракт работает из корня и из `backend`.
Общие pytest-фикстуры находятся в ближайшем `conftest.py` и подключаются через
обнаружение pytest; импортировать `conftest.py` вручную не нужно. Переиспользуемые
данные, конструкторы, ресурсы и подставные модели находятся в `backend/test_helpers`.
Новые модули и вложенные наборы тестов автоматически попадают под контракт.
Отрицательные проверки самого правила — `backend/tests/quality/test_test_import_boundaries.py`.

[import-linter](https://import-linter.readthedocs.io/en/stable/contract_types/) дополняет Ruff/Mypy: проверяет граф импортов, а не форматирование/типы. Конфигурация — `backend/.importlinter`, команда CI из корня репозитория — `uv run --locked --project backend lint-imports backend/.importlinter`.

| Contract          | Конкретное ограничение                                                                                                                                                                          |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Layers            | `di` → `presentation \| infrastructure \| persistence \| config` → `application` → `domain`; порядок сверху вниз. Pipe означает независимые siblings, не последовательную зависимость адаптеров |
| Forbidden imports | domain запрещены application/adapters/presentation/config/di и внешние sqlalchemy, fastapi, langchain_core, langchain_openai, langgraph, dishka; application запрещены реализации/SDK/config/di |
| Independence      | presentation, infrastructure, persistence независимы; не применять ко всем фичам без различия, если между ними есть законные application-контракты                                              |
| Acyclic siblings  | Запрет циклов в DI, Config, Domain, Presentation, Infrastructure, inbound DTO и ошибках. Application/Persistence целиком не включены: взаимные зависимости групп требуют отдельного разбора |

Минимальный пример синтаксиса действующего layers-контракта:

```ini
[importlinter]
root_package = solution_architect_ai
include_external_packages = True

[importlinter:contract:layers]
name = Application boundaries
type = layers
layers =
    solution_architect_ai.di
    solution_architect_ai.presentation | solution_architect_ai.infrastructure | solution_architect_ai.persistence | solution_architect_ai.config
    solution_architect_ai.application
    solution_architect_ai.domain
```

[Layers](https://import-linter.readthedocs.io/en/stable/contract_types/layers/) запрещает обратные и косвенные зависимости, но разрешает верхнему слою импортировать любой нижний: отдельно [forbidden](https://import-linter.readthedocs.io/en/stable/contract_types/forbidden/) запрещает application/domain внешние SDK (с include_external_packages=True) и инфраструктурные пакеты. Для списка внешних пакетов указываются реальные import names, не distribution names. [Independence](https://import-linter.readthedocs.io/en/stable/contract_types/independence/) выражает peer isolation; не смешиваем pipe и colon на одной строке. DI исключается из peer independence и законно импортирует реализации.

Нет blanket ignore_imports. Composition/bootstrap не реэкспортируется из корневого **init**, иначе косвенная связь создаст ложные циклы; TYPE_CHECKING imports не используются для обхода границ. Конфигурация проверяется на разрешённом примере и на искусственном forbidden import, а не только зелёным запуском пустого пакета. Acyclic contract/ручное ревью также нужны внутри слоя: один layers contract сам по себе не запрещает все циклы одного пакета.

Границы провайдеров, Config, inbound DTO/ошибок и запрет продуктовых импортов
тестов/инструментов описаны в [архитектуре backend](backend-architecture.md).
В `backend-static` дополнительно запускается `tools.check_resource_construction`:
создание SQL-ресурсов, HTTP-клиентов, пулов psycopg и Dishka-контейнеров
разрешено только явно назначенным владельцам в Composition Root. AST-проверка
различает импорты типов и вызовы, учитывает import aliases и generic-конструкторы.
Отрицательные и разрешённые примеры находятся в
`backend/tests/quality/test_resource_construction.py`; продуктовый скан входит
также в backend-unit.

## Async, хранилища и контрактные испытания

- Отмена до LLM, во время streaming/backoff, после CAS Git и при shutdown; поздний ответ не применяет proposal, HTTP disconnect не дублирует commit.
- Отдельная AsyncSession на конкурентную задачу; pool/clients/subprocess закрываются; TaskGroup не оставляет фоновые задачи и thread callbacks после lifespan.
- Два применения с expected_head: один успех и один конфликт; повтор operation_id возвращает старый результат даже после продвижения HEAD, другой payload с тем же ключом отклоняется.
- Реальные PostgreSQL + временный Git + local storage: fault injection на каждом шаге journal, включая S3 upload до DB pin и CAS до SQL completed. Для S3 — тот же FileStorage contract suite с immutable versions и отказом удаления pinned source.
- Разрешённое обновление task branch после смены main, семантический конфликт общего объекта даже при чистом Git merge; checks/approval инвалидируются, фактический merge tree/родители сверяются с разрешением.
- Один объект на двух видах, отдельный layout/label override; удаление из вида не удаляет каталог. Round-trip/детерминированный JSON, неизвестная версия, broken refs и схема миграции.
- LangChain local HTTP stub: пустой/обрезанный/refusal, невалидный JSON и Pydantic, повторная генерация, неподдерживаемая JSON Schema capability, запрет скрытого Tool Calling, общий лимит сетевых и validation retries, retries=0, deadline/cancel. Один и тот же агентный контракт для двух endpoint profiles; реальная vLLM/модель совместимость проверяется отдельным smoke, не выводится из stub.
- Clarification resume после restart, повтор ответа и повторное формирование вопросов не создают дублей; ExtractionContextBuilder учитывает closed questions, обязательные источники, budget и revision invalidation.

## Метрики качества ИИ

| Метрика                      | Что измеряем и где предел                                                                         |
| ---------------------------- | ------------------------------------------------------------------------------------------------- |
| Faithfulness                 | Поддержаны ли утверждения переданными источниками; не доказательство правильности решения         |
| Citation Faithfulness        | Подтверждает ли конкретная ссылка соответствующее утверждение; отдельно проверяем version/locator |
| Полнота генерации            | Найденные обязательные объекты/связи к размеченному эталону                                       |
| Корректность объектов/связей | Типы, семантика, направления и согласованность с требованиями, отдельно от синтаксиса JSON        |
| Полнота выявления нарушений  | Найденные дефекты к внесённым, отдельно formal/semantic                                           |
| Доля ложных замечаний        | Необоснованные замечания к выданным; нулевой знаменатель — N/A                                    |
| Необоснованные предложения   | Абсолютное число и доля без проверяемого основания, особенно против решений человека              |

Retrieval coverage/recall и пропуски обязательных источников измеряются отдельно: высокая Faithfulness не исправляет исключённый из контекста запрет. У всех метрик фиксируются определение, набор/разметка, numerator/denominator, prompt/model/backend version и параметры. Нет вымышленных порогов согласованного смыслового качества. Человек подтверждает разметку и решения; формальные валидаторы не подменяются LLM judge.

Frontend tests добавляют Light/Dark/System + reload/system change, контраст SVG/Markdown/diff, длинные русские таблицы, дерево/where-used и клавиатуру; stream cancel/reconnect/multi-chat не перемешивают сообщения. PDF-сборка документации не доказательство работы продукта.

## Дополнительные критерии корректировки архитектуры

В последующих PR разработки обязательны lifecycle-тесты фабрик/scope (успех, исключение, отмена, частичная инициализация), запрет создания ресурсных реализаций вне providers, отдельная session для concurrent tasks. Приоритеты единого Settings проверяются в development/test/production, включая вложенный env override поверх YAML и redaction ошибок.

LangGraph проверяется на interrupt/ответ/resume после перезапуска, повторный запуск узла, конкурентные независимые операции и освобождение AsyncPostgresSaver после отмены. Application/Domain отдельно проверяют частичный пересчёт по версиям входов, stale Git revision, конфликт параллельных результатов и отсутствие повторного применения предметного изменения. Domain-тесты проверяют допустимые операции/инварианты и round-trip независимого сериализатора. Проверки документарного JSON-примера в зависимом PR относятся только к сохранённому эталону и не подтверждают реализацию Domain.

Для PR 5 нужны проверки совпадения ID объектов/отношений на виде с исходной версией черновика или полным Git SHA, повторного построения без LLM, явной диагностики ошибки и читаемости SVG/PNG в чате. Для локального PlantUML проверяются запрет URL/file includes, обходов через препроцессор и активного SVG, ограничения размера, времени и параллелизма, кириллица и поддерживаемый профиль ArchiMate. Если появится редактор React Flow, его отдельные испытания охватят независимый layout видов и преобразование изменений связей в предметные команды. Для будущего OpenShift — arbitrary UID, доступ к durable data, readiness и отдельный шаг миграций, без обещания испытанного production.

Поясняющие комментарии в Python заменены именами и документацией. Технические `# nosec` сохранены: B603/B404 относятся к контролируемым CLI-векторам с проверенным executable без shell, B310 — к закреплённым HTTPS-ресурсам с проверкой данных, B104 — к listener контейнера или константам тестов без реального публичного bind. Лицензионная атрибуция сторонних компонентов сохраняется.
