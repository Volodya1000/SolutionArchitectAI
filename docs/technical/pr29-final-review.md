# PR 29: заключительные замечания архитектурного ревью

Это дополнение к [первоначальной приёмке](backend-refactor-verification.md) на
`5ce98e533a6b932f3f0fe99c804a0cbc8727f7ef`.
Изменения продолжают PR #29 в `codex/backend-architecture-refactor`; merge не выполняется.

## Разбор замечаний

| Замечание                         | Подтверждение и решение                                                                                                                                                                                                            | Код/коммиты                                                                                                                                                                                                                                                                               | Доказательство                                                                                                                                             |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Специализированный allowlist      | Подтверждено. Универсальный конфигурируемый `AllowedImportsContract`, несколько источников/целей/разрешений, строгая конфигурация, точная граница имён                                                                             | [Контракт](../../tools/allowed_imports_contract.py), [конфигурация](../../backend/.importlinter), [1f34015](https://github.com/Volodya1000/SolutionArchitectAI/commit/1f34015)                                                                                                            | Реальные CLI fixtures: второй независимый контракт, новые private-пакеты, `api_extra`, отсутствующие/неверные/неизвестные настройки                        |
| Неявные и намеренные реэкспорты   | По последующему решению собственный AST-анализатор удалён. Сохранён прямой Grimp allowlist; `implicit_reexport = false` явно закреплён, намеренные реэкспорты запрещены AGENTS.md                                                  | [Контракт](../../tools/allowed_imports_contract.py), [Mypy](../../backend/pyproject.toml), [правила](../../AGENTS.md)                                                                                                                                                                     | Негативный Mypy CLI test отклоняет неявный экспорт; позитивные пробы разрешают публичный класс и показывают предел контроля — явный экспорт mypy принимает |
| Failure mapper в публичных errors | Подтверждено. Перенесён целиком, семантика сохранена                                                                                                                                                                               | [failure_mapping.py](../../backend/src/solution_architect_ai/application/internal/workflows/extraction/failure_mapping.py), [0d89d9c](https://github.com/Volodya1000/SolutionArchitectAI/commit/0d89d9c)                                                                                  | Тесты классификации сохранённых ошибок и extraction workflow                                                                                               |
| WorkspacePublicationService       | Публичного потребителя нет, только DI. Целиком перенесён в internal architecture; технические project/creation helpers перенесены туда из TaskService                                                                              | [Сервис](https://github.com/Volodya1000/SolutionArchitectAI/blob/679bbbb/backend/src/solution_architect_ai/application/internal/architecture/workspace_publication_service.py), [679bbbb](https://github.com/Volodya1000/SolutionArchitectAI/commit/679bbbb)                                                                                        | PostgreSQL/Git/HTTP/DI tests публикации, task preparation, авторизации, изоляции и recovery                                                                |
| ActorContext                      | Серверная идентичность DI/persistence/Application. Удалён из inbound clarification DTO                                                                                                                                             | [actor_context.py](../../backend/src/solution_architect_ai/application/internal/context/actor_context.py), [0d89d9c](https://github.com/Volodya1000/SolutionArchitectAI/commit/0d89d9c)                                                                                                   | Авторизация и контекстные unit/integration tests; HTTP-схема не получила can_write                                                                         |
| Другие публичные helpers/ошибки   | Self-only методы закрыты; shared draft mapping/validation, authorized revision, operation lookup, discussion context — internal. ContextTooLarge/EvidenceValidationFailure внутренние; неиспользуемый ExtractionInterrupted удалён | [679bbbb](https://github.com/Volodya1000/SolutionArchitectAI/commit/679bbbb), [abf1fbe](https://github.com/Volodya1000/SolutionArchitectAI/commit/abf1fbe)                                                                                                                                | Существующие workflow/evidence/context/authorization/publication regression suites; strict typing и import contracts                                       |
| HTTP-специфичные DTO              | APIError, HealthStatus, DraftFailure, DocumentErrorView используются только Presentation; перенесены с сохранением имён и конфигурации                                                                                             | [api_models.py](../../backend/src/solution_architect_ai/presentation/api_models.py), [0d89d9c](https://github.com/Volodya1000/SolutionArchitectAI/commit/0d89d9c)                                                                                                                         | OpenAPI побайтно совпадает с c764ecf, generated HTTP contracts и HTTP tests                                                                                |
| ParsedDocument                    | Доменный value object намеренно сохраняется в parsed endpoint/StoredParse; дубликат DTO и формальный реэкспорт не нужны                                                                                                            | [Архитектурное решение](backend-architecture.md)                                                                                                                                                                                                                                          | Непосредственный доменный импорт сохранён; сериализация и OpenAPI неизменны                                                                                |
| Реальные исторические checkpoint  | Предыдущий InMemory тест проверял исторические поля, а не upgrade. Добавлены два checkout/процесса и реальный AsyncPostgresSaver/PostgreSQL                                                                                        | [Driver](../../tools/checkpoint_upgrade/run.py), [7232b50](https://github.com/Volodya1000/SolutionArchitectAI/commit/7232b50), [cb4154e](https://github.com/Volodya1000/SolutionArchitectAI/commit/cb4154e), [a563f00](https://github.com/Volodya1000/SolutionArchitectAI/commit/a563f00) | [Команды, сценарии и пределы](checkpoint-upgrade.md), [точные SHA/счётчики](checkpoint-upgrade-evidence.json)                                              |

## Публичные компоненты, оставленные намеренно

`StoredParse`, upload/publication recovery models, task bindings и extraction/model
provenance реально сериализуются публичными операциями и HTTP endpoint. `SourceContent`
передаёт bytes и metadata публичной операции чтения источника. Они остаются inbound:
перенос потребовал бы одинаковых DTO или изменения схем. Domain types можно разумно
переиспользовать. Outbound/internal зависимости конструкторов остаются доступны DI;
публичные методы операций не раскрывают технические outbound/internal модели.
Generation/transaction errors остаются типизированными ошибками контрактов адаптеров.

## Регрессионные доказательства и ограничения

Контроль импортов упрощён по принятому решению: удалены `tools/import_origins.py`, связанные методы контракта и тесты, проверявшие исключительно собственное разрешение символов, scopes и многоуровневых реэкспортов. Эти сценарии больше не объявляются автоматически защищёнными. Тесты остальных требований, включая прямые/относительные/TYPE_CHECKING импорты, границы имён, валидацию конфигурации, второй экземпляр контракта, DI и внутренние зависимости сервисов, сохранены.

Существующий strict mypy уже запрещал неявный реэкспорт. Теперь `implicit_reexport = false` закреплён явно; небольшой негативный тест запускает реальный mypy с конфигурацией проекта и проверяет `[attr-defined]`. Позитивная проба подтверждает, что конструктор публичного сервиса может использовать внутренний тип. Отдельная проба показывает ограничение: `as Port` делает экспорт явным и разрешается mypy. Ruff запрещает wildcard import (`F403`).

Allowlist не анализирует происхождение символов, области видимости и цепочки реэкспортов. Явные экспорты, доступ через модуль и динамическое получение атрибутов не получают универсальной архитектурной защиты; намеренная публикация внутренних/outbound компонентов запрещена [AGENTS.md](../../AGENTS.md) и проверяется на review. [Архитектурные правила](backend-architecture.md) описывают эту границу без обещания полной невозможности обхода. Прикладной код, HTTP/DI и инструмент PostgreSQL upgrade этим упрощением не меняются; новых зависимостей нет.

Upgrade проверяет реальную старую версию `c764ecf44bcffdb587b85058ab0587c2c09ab941`,
не созданное новым графом псевдоисторическое состояние. Детерминированные запросы
A/B/C/D/E: `1→4`, `3→3`, `3→4`, `2→2`, `3→3`. В A это ровно две оставшиеся extraction
части и один clarification call. В C отдельная проверка оставляет обязательный
конфликт незавершённым. Повтор исполнения не добавляет LLM calls/results/decisions/revisions.
Проверка активного времени устанавливает монотонный учёт, предел и снятие active segment,
а не побитовое равенство измерений wall clock. Это эксперимент указанного upgrade,
не доказательство совместимости любых версий зависимостей или схем.

OpenAPI экспортирован отдельно из базового checkout и текущего продукта:
417346 байт, SHA-256 `e4cc12664b2ea5c1de7362d0c2a74c5dd64ce4cce3041fbf3d88570ffb9147cb`.
URL, методы, operation IDs, статусы, component names и схемы не менялись.
SSE/auth/validation проверяются существующими assembled HTTP integration tests.

## Команды приёмки

Из корня, с закреплёнными Python 3.13/uv и pnpm 12.21.0:

```bash
uv run --locked --project backend python -m tools.quality backend-static
uv run --locked --project backend python -m tools.quality backend-unit --coverage
uv run --locked --project backend python -m tools.quality quality-probes
uv run --locked --project backend python -m tools.quality backend-integration --coverage
uv run --locked --project backend python -m tools.quality frontend-static
uv run --locked --project backend python -m tools.quality frontend-unit --coverage
uv run --locked --project backend python -m tools.quality frontend-build
uv run --locked --project backend python -m tools.quality repository-static
uv run --locked --project backend python -m tools.quality contracts
uv run --locked --project backend python -m tools.quality security
```

Quality probes временно создают frontend defect fixtures, поэтому локально их нельзя
запускать одновременно с frontend static. В CI jobs изолированы. Пороги покрытия,
правила статических проверок и обязательный CI не ослаблялись. Итоговые результаты
и точный последний CI run фиксируются в PR; предыдущие успешные SHA не подменяют
проверку последнего коммита.

## Исторические результаты на 21526e5 до упрощения контроля импортов

- Backend unit/adapter/fast-quality: 775 passed, 1 Windows-specific skip.
- Дополнительные quality probes: 115 passed, включая 63 boundary CLI cases.
- Реальные PostgreSQL/LangGraph/HTTP/DI/Git integration: 410 passed.
- Объединённое branch coverage: 93.50%, обязательный минимум 90% сохранён.
- Frontend static/typecheck/build и 130 tests: passed; pnpm 12.21.0.
- Repository static, generated HTTP contracts/type probes, dependency security audit: passed.
- Циклы импортов: отсутствуют в 302 product modules.

Песочница среды первоначально блокировала завершение простого `asyncio.to_thread`;
тот же минимальный пример и все тесты прошли с разрешённым доступом среды.
Непривилегированному пользователю Compose-контейнера также потребовались обычные
read-права локального checkout. Это исправления локальных прав/запуска, без
изменения продукта, тестовых исключений или CI. Quality probes и frontend static
перезапущены последовательно после обнаруженной гонки временных defect fixtures.

Усиленный эксперимент повторён на чистом объединённом продукте
`f4163759b24c990a578758e03e71b4e483c58a18`: все A–E пройдены, исходники старого checkout
не менялись, база между версиями не очищалась. [JSON результата](checkpoint-upgrade-evidence.json)
фиксирует этот SHA, operation/run IDs, статусы, запросы, циклы/resume versions и учёт времени.
Дополнительная проверка assertions отклонила 21 мутацию сохранённых доказательств.
Backend static полностью пройден: Ruff/format, strict Mypy 516 files, Pylint 10/10,
Bandit, шесть import contracts и WPS231; исключения/пороги не добавлялись.

## Приёмка упрощённого контроля импортов

Локально пройдены 42 профильных boundary/Mypy/gate теста, полный набор из 86 quality probes и проверки документации. Пройден backend-static: Ruff/format, strict mypy (515 файлов), Pylint, Bandit, шесть import contracts и WPS231. Негативный mypy-тест перестаёт проходить при временном `implicit_reexport = true`; после восстановления `false` все три mypy-пробы проходят. Независимое ревью не нашло существенных замечаний.

Контракт сокращён со 139 до 95 строк; удалён 293-строчный анализатор. Не менялись продуктовый код, lockfile, уровни покрытия и checkpoint-инструмент. Полный PostgreSQL upgrade локально повторно не запускался: его предыдущие воспроизводимые результаты сохранены выше. Результаты текущего обязательного CI фиксируются в PR для нового SHA, а не выводятся из прежнего зелёного запуска.
