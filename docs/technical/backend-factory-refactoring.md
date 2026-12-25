# Рефакторинг фабрик и области задачи в backend

[Архитектура backend](backend-architecture.md) · [Разрешение зависимостей](architecture-di.md)

Исходный 6A — `40a00ec9a72056ce4c2f890ec955331a24037dee`.
Основной коммит рефакторинга backend — `60c015253323a16cc3bdb8e23c651afbae2d52ef`.
Следующие коммиты завершают документацию, команду smoke и аннотации Dishka.
Исходный 6B — `c5015f3335c3c9a2b20bd5ebce8944abf3d6080a`.
Проверки конечных HEAD обеих веток публикуются в описаниях
[PR 33](https://github.com/Volodya1000/SolutionArchitectAI/pull/33) и
[PR 34](https://github.com/Volodya1000/SolutionArchitectAI/pull/34).

## Изменение зависимостей

Создание задачи шло из роутера через `TaskService.create` в
`ScopedArchitectureFactory`. Фабрика координировала подготовку проекта/задачи
и Git-инициализацию. Draft base авторизовал задачу отдельно для publication,
history и draft. Proposal повторяло авторизацию через history. Proposal и
diagram получали actor, codec и store из объектов соседних сервисов.

```text
HTTP → WorkspacePublicationService.create_task
     → TaskStore: подготовка задачи и журнала в одной транзакции
     → авторизованный ArchitecturePublicationService → инициализация Git

HTTP → scoped-фабрика → TaskContextResolver → TaskService → TaskStore
     → один ArchitectureTaskContext → scoped Application service
     → StoreContext.open() на каждой прикладной границе
ArchitectureRecovery → workspace journal → RecoveryFactory → сохранённый actor
```

`ArchitectureTaskContext` объединяет binding, actor и способ открыть
транзакцию. Общие функции читают черновик, статус и авторизованную Git-редакцию.
Proposal preflight использует согласованную транзакцию проверки текущей и
импортированной неизменяемой редакции. Проверки при записи и после захвата
блокировки остаются в существующих транзакциях.

## Инвентаризация фабрик

| Фабрика | Потребители и основание сохранения |
| --- | --- |
| `ScopedArchitectureFactory` | Draft, analysis, history, publication, draft base и восстановление. Связывает авторизованный контекст с codec, источниками и Git-зависимостями. Сценарий создания задачи и перенаправления подготовки/чтения журнала переехали в Application. |
| `ScopedProposalFactory` | Proposal HTTP и асинхронная генерация. Привязывает хранилище предложений и preflight к одной задаче, использует APP runtime исполнителя. |
| `ScopedDiagramFactory` | HTTP-диаграммы и проекция карточек чата. Привязывает SQL-адаптер к задаче и подключает генератор. |
| `RecoveryFactory` | Узкий контракт сборки сервиса восстанавливаемой операции. Проверяет сохранённую привязку задачи/репозитория/ветки и использует исходного actor. Чтение журнала принадлежит workspace-операции. |

Три конкретные фабрики живут в `Scope.APP` и собирают новые сервисы для
каждого вызова. Изменяемые данные задачи принадлежат сервису операции.
`TaskContextResolver` хранит только APP-зависимости и создаёт контекст после
авторизации. Входящие порты отделяют Presentation от DI.

Новых дженериков нет. Draft и analysis имеют одинаковую политику записи
и разные методы одной конкретной фабрики. Единый generic `for_task` потребовал
бы отдельных адаптеров для этих методов. Proposal требует actor с правом записи,
а состояние черновика проверяет preflight. Diagram сначала разрешает чтение
задачи и отдельно проверяет writer при создании диаграммы. Publication собирает
несколько сервисов, recovery разрешает сохранённую операцию.
`StoreContext[StoreT]` продолжает типизировать границы транзакций.

## Хранилища и оставшийся долг

| Хранилища | Привязка и граница |
| --- | --- |
| Chat, Extraction | `DEFAULT_TASK_ID` поддерживает существующий чат и extraction. Динамическая задача затронет HTTP и идентичность исторических run/checkpoint. |
| Document | Явный task ID для текущих документов. Immutable source pins читают историческую версию в разрешённом workspace. |
| Clarification, Discussion | Actor задаёт задачу. Discussion объединяет проверки чата, документов и уточнений в коротких транзакциях. |
| Task | Поиск task ID в разрешённом workspace с проверкой actor и repository. Задача и начальная запись журнала используют одну сессию. |
| Architecture, Publication | Actor привязан к задаче. Workspace-проверки и блокировки выполняются внутри транзакций. Черновик, реестр, source reservations и журнал используют общую сессию для атомарности. |
| Proposal | Actor и workspace получены из одного контекста. Чат, lifecycle и replay сохраняют область task/workspace. Startup recovery прерванных предложений охватывает настроенный workspace. |
| Diagram | Task ID установлен при создании store. Запись проверяет task ID снимка и сохраняет сообщение и SVG атомарно. |

APP-конфигурация поставляет одного серверного actor и workspace. Поддержка
нескольких акторов потребует отдельной идентичности запроса. Связь
proposal/architecture внутри одной SQL-сессии сохраняет атомарную запись 6B.
SQLAlchemy и psycopg/LangGraph используют отдельные пулы.
`session.begin()`, timeout, освобождение соединений, rollback,
SQLSTATE `40P01`/`40001` и стратегия retry сохранены.

## Измерения

| Метрика | До | После |
| --- | ---: | ---: |
| Конкретные scoped-фабрики | 3 | 3 |
| Протоколы фабрик, включая recovery | 6 | 6 |
| Прямые async-перенаправления без логики в затронутых модулях | 4 | 1 |
| Провайдеры с одним прямым `return` в затронутых DI-модулях | 31 | 5 |
| Места сборки binding, actor и architecture store context | 3 | 1 |
| Начальные `resolve_task` для draft base | 3 | 1 |
| Начальные `resolve_task` для proposal | 2 | 1 |
| Начальные SELECT для draft base на успешном пути | 6 | 2 |
| Начальные SELECT для proposal на успешном пути | 4 | 2 |
| Физические строки затронутых файлов `backend/src` | 3098 | 3103 |
| Локальный backend coverage, строки и ветви | 92.76% | 93.28% |
| Локальная PostgreSQL/Git интеграция | 454 passed | 454 passed |
| GitHub Actions | [Исходный зелёный 6A](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/46686102827) | [Итоговый 6A](https://github.com/Volodya1000/SolutionArchitectAI/pull/33/checks) |

AST-подсчёт провайдеров включает простые конструкторы и возврат готовой
зависимости. Оставшиеся методы обслуживают конфигурацию, optional binding,
конструктор с defaults или специализированный store. Два unit-теста
зафиксировали исходные счётчики 3 и 2 и проверили итоговый счётчик 1.
SELECT рассчитаны статически по успешному пути `resolve_task`, где читаются
task row и repository через project. Метрика охватывает сборку сервисов.
Coverage получен локально на быстрых и интеграционных тестах с branch coverage.
На исходном SHA один timing-тест потребовал повторной проверки.

## Приёмка и доказательства

| Критерий | Статус и доказательство |
| --- | --- |
| A-01, A-07 | Выполнено. Сценарий create/initialize и replay в [WorkspacePublicationService](../../backend/src/solution_architect_ai/application/services/workspace_publication_service.py). Атомарность и сбой Git проверяет [task branch recovery](../../backend/tests/integration/test_task_branch_recovery.py). |
| A-02, A-03, A-04 | Выполнено. Один контекст в [DI](../../backend/src/solution_architect_ai/di/providers/architecture.py), [proposal factory](../../backend/src/solution_architect_ai/di/providers/proposals.py) и [регрессиях сборки](../../backend/tests/unit/test_publication_dependency_resolution.py). |
| A-05, A-08 | Выполнено. Явные зависимости и общие [операции чтения](../../backend/src/solution_architect_ai/application/internal/architecture/workspace/architecture_reads.py) заменили цепочки полей. [Preflight](../../backend/tests/unit/test_proposal_preflight.py) проверяет идентичность источников. |
| A-06, A-09 | Выполнено. [Inbound](../../backend/src/solution_architect_ai/application/protocols/inbound/architecture_protocols.py) описывает сборку сервисов. [Recovery](../../backend/src/solution_architect_ai/application/protocols/outbound/architecture_recovery_protocols.py) специализирован. DI использует штатные `alias` и `provide`. |
| A-10 | Выполнено в границах 6A. [DiagramStore](../../backend/src/solution_architect_ai/persistence/diagrams.py) закреплён за task ID. Остальные различия перечислены выше. |
| Clean Architecture, простота и зависимости | Выполнено. Шесть import-linter контрактов, строгий Mypy, Ruff, Pylint, Bandit и WPS231 прошли штатный backend-static. |
| SQL, авторизация и изоляция | Выполнено. [Store contexts](../../backend/tests/integration/test_store_contexts.py), [retry](../../backend/tests/unit/test_transaction_runner.py), [task scope](../../backend/tests/integration/test_architecture_scope.py), [parallel base review](../../backend/tests/integration/test_architecture_dependencies.py) и [recovery](../../backend/tests/integration/test_architecture_publication_recovery.py) пройдены. |
| HTTP/OpenAPI | Выполнено. Автономные экспорты 6A совпали побайтно. Typed Depends сохранили порядок валидации и авторизации. |
| Этап 6A и профильные регрессии | Выполнено локально. 908 быстрых тестов, один Windows-only skip и 454 интеграционных теста с PostgreSQL, Git, PlantUML и fake LLM. Среди них [proposal API](../../backend/tests/integration/proposals/test_generation.py), [proposal store](../../backend/tests/integration/test_proposals_store.py) и [диаграммы](../../backend/tests/integration/test_diagrams_api.py). |
| Синхронизация и повторная проверка 6B | Сохранены все 15 коммитов. 36 адресных тестов проверили scope, приёмку и Git ref guard. Fake LLM завершила предложение после HTTP 202, версия и HEAD остались исходными. Replay принятия вернул прежнюю квитанцию с digest одной новой версии. Отдельная публикация продвинула HEAD. [PR 34](https://github.com/Volodya1000/SolutionArchitectAI/pull/34). |
| Итоговый CI 6A и 6B | [Проверки 6A](https://github.com/Volodya1000/SolutionArchitectAI/pull/33/checks) · [Проверки 6B](https://github.com/Volodya1000/SolutionArchitectAI/pull/34/checks). |
| Документация и история Git | Выполнено. Обновлены архитектура, DI и changelog. Синхронизация 6B использует rebase поверх 6A. |

## Self-review

- Сложность уменьшилась за счёт одного разрешения и устранения сборки
  соседних сервисов для чтения черновика. Общие операции имеют одну
  реализацию. Проверка прав на входе и проверка под SQL-блокировкой
  отвечают за разные моменты времени.
- Новый scoped-сервис может получить авторизованную привязку и подключить
  свой store напрямую. Узкий recovery-контракт продолжает использовать
  владельца сохранённой операции.
- Изменения охватывают стык Application, DI, HTTP и затронутых адаптеров.
  Fixtures используют явные зависимости. Проверки несовместимой сборки
  заменены проверками единого контекста и поведения API.
- Результаты независимого ревью и точные SHA сопровождают оба PR. Смысловая
  приёмка реальными моделями остаётся отдельной задачей 6A и 6B.
- При наличии полноценного динамического task scope можно было бы заменить
  фабрики разрешением в контейнере. Текущий подход позволяет выполнить
  HTTP-валидацию до авторизации и использовать те же сервисы в фоне.

## Финальные исправления R-01–R-04

Исходные HEAD: 6A `d6177bf15ce52e67a0f3d59d9c841bd6bfd67476`,
6B `69613fbd182cbc5ebf9bb031abb9864cf94c9b3b`.
Оба PR — draft; merge запрещён. Принятые A-01–A-10 не пересматриваются.

| Замечание | Статус | Реализация | Доказательство | Ограничения |
| --- | --- | --- | --- | --- |
| R-01. Синхронизация | Выполнена в 6B | Rebase всех содержательных изменений 6B поверх финального 6A `37094473c11a7ccaf36c320fdd8fc22de9850224`; конфликты разрешены по контрактам | `merge-base` совпадает с финальным 6A; range-diff и адресные acceptance/Git/source/lifecycle регрессии | Итоговый SHA 6B и точный CI run указаны в описании PR #34 |
| R-02. Clean Architecture | Исправлено | Application lifecycle задаёт типизированные deadline/restart переходы и транзакцию; Infrastructure executor управляет sweep и остановкой; DI только связывает | 51 адресный PostgreSQL-тест; 911 быстрых тестов, один Windows-only skip | Финальная обязательная проверка — CI точного HEAD |
| R-03. Смысловая приёмка | Заблокирована | Проверены существующие evaluator, девять frozen сценариев и критерии; выполнены разрешённые пробные обращения к реальной модели | Два зафиксированных HTTP 429 `RESOURCE_EXHAUSTED`, дневная free-tier квота 20 исчерпана | Нет 27 наблюдений, подтверждения structured output или заключения архитектора; смысловая приёмка открыта |
| R-04. Нестабильный тест | Исправлено | Writer передаёт backend PID через Future; observer проверяет живой `pg_blocking_pids` конкретного writer | Старый observer с предварительным снимком статистики: timeout; исправленный: 3/3 адресных прогона прошли | Первоначальный локальный traceback не сохранился; причина воспроизведена отдельным экспериментом |

### Разделение ответственности и конкурентные гарантии

[proposal_lifecycle.py](../../backend/src/solution_architect_ai/application/internal/architecture/proposals/proposal_lifecycle.py)
содержит `DEADLINE_TERMINATION`, `RESTART_TERMINATION`, общую deadline-политику
для позднего результата и `recover_proposals`. Это существующий lifecycle,
без нового сервиса, framework или событий. Frozen `ProposalTermination`
содержит ожидаемое состояние, целевое состояние и диагностику.

[Store](../../backend/src/solution_architect_ai/persistence/proposals/store.py)
получает переход и cutoff от Application. Он фильтрует workspace,
берёт `SELECT FOR UPDATE` и для expiry — `SKIP LOCKED`; записи читаются
с `populate_existing`, ожидаемое состояние проверяется повторно перед записью.
Выборка и изменения остаются в одной `StoreContext.open()` транзакции.
При позднем результате deadline проверяется после блокировки с той же
Application-политикой. Результат не перезаписывает отмену или другое
терминальное состояние. SQLAlchemy в Application не добавлен.

[Executor](../../backend/src/solution_architect_ai/infrastructure/concurrency/proposal_executor.py)
восстанавливает попытки перед стартом периодической проверки, отменяет и
дожидается sweep, затем останавливает генерации. DI подключает две операции
через `partial` и ресурсный context manager. TaskContextResolver, TaskAccess,
специализированные фабрики, generic StoreContext и отдельные пулы сохранены.

Регрессии проверяют deadline до sweep, поздний ответ, повторный recovery,
неизменность готового результата, другой workspace и отмену под SQL-блокировкой.
Expiry пропускает занятую строку, а следующий sweep и late finish сохраняют
победившую отмену. Существующие store-context тесты подтверждают rollback и
освобождение соединений при ошибке и отмене. Adapter-тест ожидает завершения
как sweep, так и генерации при shutdown.

### Причина R-04

Точный тест:
`test_architecture_scope.py::test_reconciliation_is_rechecked_after_waiting_for_task_row_lock`.
Исходный observer перечислял PID через `pg_stat_activity` внутри одной
транзакции. Если первый снимок был получен до открытия writer-сессии,
последующие запросы не видели её PID. Предварительное чтение статистики
детерминированно воспроизвело timeout на прежнем алгоритме.
Регрессия сохраняет это предварительное чтение; Future сообщает реальный PID,
а `pg_blocking_pids(pid)` читает живое состояние lock manager.
Трёхсекундная граница сохранена, polling sleep удалён, retry/skip/xfail нет.
Это дефект синхронизации теста; ошибка продукта в этом эксперименте не выявлена.
Исходное сообщение PR связывает timeout с полным параллельным прогоном;
его точный локальный traceback недоступен, поэтому тождество исходного
происшествия и воспроизведения не утверждается.

### Реальная модель и условия приёмки R-03

Настроены модель `gemini-3-flash-preview` и endpoint
`https://generativelanguage.googleapis.com/v1beta/openai/`.
Пользователь разрешил несколько пробных вызовов и полную серию при успешном
ответе. Два зафиксированных ответа — 429 `RESOURCE_EXHAUSTED`:
`generate_content_free_tier_requests`, дневной лимит 20 для `gemini-3-flash`.
Провайдер предложил повтор примерно через 12,5 часа. Успешных ответов нет,
серия не запускалась, автоматические повторы и смена модели не выполнялись.
Пробный запрос: temperature 0, output cap 256, timeout 30 секунд.
Данные token usage и фактических затрат провайдер не вернул.

Неизменный `design-reporting-v1` содержит DR-01–DR-09; три повтора дают
27 наблюдений. Планируемый профиль существующего runner: `json_text`, context
65536, output 4096, service tokens 256, parallelism 1, максимум 4 запроса
на наблюдение (до 108), включая network/correction retries. Этот профиль
не проверен успешным ответом Gemini. CLI evaluator намеренно принимает только
loopback `/v1`: облачный endpoint потребует отдельно проверенного узкого
подключения после восстановления квоты. Это ограничение не обходилось.

Для DR-01–DR-09, повторов 1–3: результат, ошибки валидации, качество решения,
faithfulness источников, инварианты и соответствие критериям **не оценены**.
Ни один сценарий не исключён. Frozen manifest
`46ae052b6fdaccadabebf73c0b7d29de4c0ed459a506e36c3039310ace45f598`
и annotations не менялись. Человеческие метрики и мотивированное заключение
архитектора обязательны; fake LLM и инженерные тесты их не заменяют.

### Проверка и self-review

Локально для 6A: 911 unit/adapter/quality tests passed, один Windows-only skip;
51 адресный PostgreSQL-тест passed; observer R-04 — 3/3 адресных прогона.
Frontend lint, typecheck и 170 Vitest-тестов с coverage прошли.
Offline OpenAPI/TypeScript/Zod проверены `api:check`, HTTP diff R-02 отсутствует.
Действующий backend-static включает Ruff, strict Mypy, Pylint, Bandit,
шесть import-linter контрактов и cognitive complexity без ослабления правил.
Точные итоговые SHA и результаты всех обязательных CI jobs, включая coverage,
security и Playwright, фиксируются в описаниях PR после публикации.

Self-review: транзакционная граница не разорвана, SQL lock order и защита
терминального результата сохранены; deadline/restart не выбираются в DI/store.
Accepted factory refactoring не изменён. Новых публичных Protocol, глобального
состояния задачи и SQLAlchemy-зависимостей Application нет. Отдельное read-only
ревью диффа завершено: Critical/Important замечаний нет; внешняя приёмка архитектора остаётся
отдельной от проверки кода. Merge не выполняется.


### Согласование финального 6B

Финальный 6A — `37094473c11a7ccaf36c320fdd8fc22de9850224`.
[Все jobs CI 6A, включая verify, прошли](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/46727403489).
Исходный 6B — `69613fbd182cbc5ebf9bb031abb9864cf94c9b3b`, его старая база —
`96952912bfd2423447ea8e85a49b29b3390070dd`. Rebase сохраняет содержательные
изменения всех 16 исходных коммитов, включая дополнительную регрессию сборки.
Генерация контрактов и подключение публикации объединены в один коммит:
промежуточная конфликтующая схема в историю итоговой ветки не включена.
`git merge-base HEAD 3709447` возвращает полный SHA финального 6A.
Команда сравнения: `git range-diff 9695291..69613fb 3709447..HEAD`.
Изменения patch identity ожидаемы у service/DI, typed models, сгенерированных
контрактов и карточки; исходные Git ref guard, snapshot capture, publication
comparison и browser acceptance сохранены содержательно.

Конфликты разрешены следующим образом:

- `ProposalService` сохраняет новую admission-проверку 6A, repository → workspace
  → draft порядок блокировок, runtime retry и отдельную авторизацию источников;
  подключает acceptance и безопасную stale-проекцию 6B. Один TaskContextResolver
  и один task context сохранены. Общий RepositoryLock явно передаётся через
  существующий APP ProposalRuntime; task-specific состояние туда не добавлено.
- `ProposalStore.replay` возвращает краткую квитанцию 6A; `replay_acceptance`
  проверяет ту же область и digest, затем читает полную неизменяемую квитанцию
  принятия. Acceptance сохраняет ровно рассмотренный ProposalView вместе с
  accepted version/digest/audit в той же SQL-транзакции. Нельзя заменять receipt
  последним состоянием карточки: stale результат может впоследствии измениться.
- `validated_candidate` воспроизводит typed previous-proposal context из
  неизменяемого manifest. Регрессия дочернего предложения сначала падала с
  `proposal_review_conflict`, после исправления принимает тот же кандидат.
  Полный manifest, input/review/candidate digest и точный diff по-прежнему
  сравниваются; исторические записи без previous context сохраняют совместимость.
- Frontend сохраняет progress `/status`, свежий защищённый GET карточки,
  enum статусов/действий и краткие команды 6A. Accept декодируется полной
  generated-схемой 6B, затем актуализируется чтением сервера. Publication
  доступна только после review; исходный и stale diff разделены.
- OpenAPI, TypeScript и Zod перегенерированы из объединённого backend.
  Новые поля/enum/receipt 6A не заменены старой схемой 6B. Browser-тесты
  исходного 6B, migration 0017, исходные snapshot identity/digest и диаграммы
  остались в итоговом дереве.

Адресная интеграция 6B: 77 PostgreSQL/Git tests passed, включая реальные ref
transactions, потерю ответа, replay после изменения HEAD, rollback receipt,
гонки принятия с reject/revise, чужой scope, поздний результат и lifecycle 6A.
Быстрый набор 6B: 923 passed, один Windows-only skip. Дополнительно два UI-файла
приёмки, публикации и stale comparison: 19 tests passed. Полный Vitest: 189 passed;
frontend lint/typecheck, generated contracts и backend-static прошли.
Независимое read-only ревью итогового 6B не нашло Critical/Important замечаний.
Итоговые статические,
frontend, coverage, security и browser gates относятся к окончательному SHA,
опубликованному в PR #34, и подтверждаются его обязательным GitHub Actions run.

| Сквозное требование | Проверка в итоговом дереве |
| --- | --- |
| 1–4: HTTP 202, preview без записи, исторические источники, reject/cancel/revise | `test_proposal_execution.py`, `integration/proposals/`, `proposals.spec.ts` |
| 5–8: точный review, одна версия, атомарные audit/receipt и потерянный ответ | `test_proposal_acceptance_transactions.py`, `test_proposal_acceptance.py`, `proposal-acceptance.spec.ts` |
| 9–11: ref guard, принятие без Git commit, отдельная публикация | `test_git_ref_guard.py`, `test_proposal_acceptance_transactions.py`, `proposal-acceptance.spec.ts` |
| 12–13: исторические digest/identity и pinned diagrams | `test_diagrams_api.py`, `proposal-acceptance.spec.ts` — original Git SHA / accepted draft V+digest / published SHA |
| 14–15: actor/task/workspace/repository, typed Depends | `test_proposals_store.py`, `integration/proposals/`, `test_publication_dependency_resolution.py`, acceptance scope tests |
| 16: согласованные backend/frontend контракты | offline `api:check`, strict Mypy, frontend typecheck и CI contracts |

Финальные SHA и ссылки на завершённые CI runs фиксируются в описаниях PR,
чтобы отчёт не создавал самоссылку на SHA собственного документационного коммита.
Инженерная готовность определяется успешным `verify` каждого итогового HEAD.
Продуктовая готовность 6A/6B остаётся заблокированной R-03: необходимы доступная
реальная модель, все 27 наблюдений и предметное заключение архитектора.
Оба PR остаются draft, merge не выполнялся.

Дополнительная browser-проверка после согласования контрактов: оба opt-in
сценария выполнены на отдельных disposable PostgreSQL databases и Git/FileStorage
roots с настоящим Chromium, backend, frontend и PlantUML; fake LLM — только
для инженерной проверки. `proposals.spec.ts`: 1 passed; `proposal-acceptance.spec.ts`:
1 passed. Подтверждены HTTP 202, preview без изменения V/digest/HEAD,
reject/reload/revise, потеря ответа после acceptance commit, reload/replay той же
квитанции, ровно V3, отдельная публикация и три настоящих исторических SVG.
Старый 6B browser test ожидал ProposalView от start; теперь декодирует
ProposalReceipt, как требует новый 6A. Существующие проверки принятия и публикации
не ослаблены, таймауты не увеличены.

Профиль smoke: fake-chat, json_text, context 65536, output 4096,
approximate_chars_per_token 4. Первоначальный запуск с коэффициентом 1 честно
остановился на `context_too_large` после расширения manifest 6A; этот guard
сохранён. Исправлена воспроизводимая команда в существующей design-demo
документации. Это не подтверждает бюджет контекста реальной модели и не меняет
её критерии приёмки. Первые попытки запуска disposable-стенда также выявили
разделение browser/backend env и занятый порт; продуктовый код ради них не менялся.
CI 6A дополнительно подтвердил 478 PostgreSQL/Git integration tests.
Адресные acceptance-тесты на опубликованном 6B прошли: 14 passed;
остались два прежних Alembic deprecation warnings, не относящихся к lifecycle.
