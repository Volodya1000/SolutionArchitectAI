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
| A-02, A-03, A-04 | Выполнено. Один контекст в [DI](../../backend/src/solution_architect_ai/di/architecture.py), [proposal factory](../../backend/src/solution_architect_ai/di/proposals.py) и [регрессиях сборки](../../backend/tests/unit/test_publication_dependency_resolution.py). |
| A-05, A-08 | Выполнено. Явные зависимости и общие [операции чтения](../../backend/src/solution_architect_ai/application/internal/architecture/architecture_reads.py) заменили цепочки полей. [Preflight](../../backend/tests/unit/test_proposal_preflight.py) проверяет идентичность источников. |
| A-06, A-09 | Выполнено. [Inbound](../../backend/src/solution_architect_ai/application/protocols/inbound/architecture_protocols.py) описывает сборку сервисов. [Recovery](../../backend/src/solution_architect_ai/application/protocols/outbound/architecture_recovery_protocols.py) специализирован. DI использует штатные `alias` и `provide`. |
| A-10 | Выполнено в границах 6A. [DiagramStore](../../backend/src/solution_architect_ai/persistence/diagrams.py) закреплён за task ID. Остальные различия перечислены выше. |
| Clean Architecture, простота и зависимости | Выполнено. Шесть import-linter контрактов, строгий Mypy, Ruff, Pylint, Bandit и WPS231 прошли штатный backend-static. |
| SQL, авторизация и изоляция | Выполнено. [Store contexts](../../backend/tests/integration/test_store_contexts.py), [retry](../../backend/tests/unit/test_transaction_runner.py), [task scope](../../backend/tests/integration/test_architecture_scope.py), [parallel base review](../../backend/tests/integration/test_architecture_dependencies.py) и [recovery](../../backend/tests/integration/test_architecture_publication_recovery.py) пройдены. |
| HTTP/OpenAPI | Выполнено. Автономные экспорты 6A совпали побайтно. Typed Depends сохранили порядок валидации и авторизации. |
| Этап 6A и профильные регрессии | Выполнено локально. 908 быстрых тестов, один Windows-only skip и 454 интеграционных теста с PostgreSQL, Git, PlantUML и fake LLM. Среди них [proposal API](../../backend/tests/integration/test_proposals_api.py), [proposal store](../../backend/tests/integration/test_proposals_store.py) и [диаграммы](../../backend/tests/integration/test_diagrams_api.py). |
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
