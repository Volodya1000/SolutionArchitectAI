# Техническая архитектура SolutionArchitectAI

[Промпты, версионирование и выпуск редакции](prompt-architecture.md) · [Замеры и ограничения Gemini](evidence/prompt-architecture/experiments.md)

[Замер времени одного запроса и история результатов](request-timeout.md)

Реализованные границы backend: [публичный Application, workflows и адаптеры](backend-architecture.md).

Принятое решение по документам: [ADR 0001 — сохранить парсеры и адаптивные бюджеты](adr/0001-document-context.md).
Исследование закрыто; Docling и PR #72 в production не внедряются.

Поставлены обзор и область задачи, работа от BRD к предложению, память, эскизы, данные и взаимодействия. Ближайшая цель — [самостоятельное испытание P01–P10](pilot/README.md). [Условия передачи](pilot/release.md) · [Единый roadmap и статусы 23 этапов](pull-request-roadmap.md) · [Актуальный UX-реестр](mockup-parity.md).

Историческая оценка LLM-стека от 12 ноября 2026 года опиралась на [ChatOpenAI](https://docs.langchain.com/oss/python/integrations/chat/openai), [LangGraph](https://docs.langchain.com/oss/python/langgraph/graph-api) и [PostgreSQL checkpointer](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint-postgres). Установленные версии определяют [backend lock](../../backend/uv.lock) и [frontend lock](../../frontend/pnpm-lock.yaml).

## Общая модель и рабочее место

Одно корпоративное архитектурное пространство имеет один общий архитектурный Git-репозиторий. Каталоги систем, компонентов, данных, интерфейсов, отношений и решений образуют предметную модель с устойчивыми ID. Дерево представлений организует её срезы, а не копии объектов. Изменение общего сервиса влияет на все использующие его представления; расположение, масштаб, группировки и локальные подписи принадлежат конкретному представлению.

Проект группирует задачи и требования. Задача хранит цель, чаты, предложения, затронутые ID и привязку к рабочей ветке. Она не владеет отдельной копией корпоративной архитектуры. `main` содержит согласованную общую модель; под задачу создаётся ветка от точного актуального `main`. Принятие предложения, коммит, архитектурное согласование и merge — разные события.

**`main` — основная ветка приложения. `main` ниже также обозначает ветку отдельного архитектурного репозитория, которым будет управлять приложение.** Постоянной `dev` нет. ИИ не выполняет merge и не согласовывает собственные предложения. GitLab MR не обязателен для MVP.

```mermaid
flowchart TD
    UI[React: дерево, свойства, чат] --> API[FastAPI]
    API --> UC[Application: use cases и права]
    UC --> LG[LangGraph: процесс проектирования]
    LG --> AG[Агенты через AgentRequest/AgentResult]
    AG --> LC[LangChain: LLM]
    UC --> D[Domain: общая модель и инварианты]
    UC --> P[Порты Application]
    P --> DB[PostgreSQL: операции и чаты]
    P --> G[Git: JSON и проверки]
    P --> F[Файлы: local или S3]
    P --> L[LLM и рендеринг]
```

Диаграмма показывает целевой процесс. Стрелки обозначают вызовы. Направления зависимостей и отдельный пакет Persistence описаны в [backend.md](backend.md).

| Область | Решение | Подробности |
| --- | --- | --- |
| Backend | Python 3.13, uv, FastAPI, Dishka, PostgreSQL, SQLAlchemy 2.x, Alembic, Pydantic | [Backend](backend.md) |
| LLM и граф | langchain-core, langchain-openai, Pydantic, StructuredOutputGenerator; LangGraph + PostgreSQL checkpoints для многоэтапного проектирования | [Генерация](structured-output.md), [граф](agent-pipeline.md) |
| Модель | Python Domain Model с валидаторами; JSON для сохранения/восстановления | [Модель и хранение](domain-model.md) |
| Состояние | PostgreSQL / Git / local или S3; журнал и восстановление вместо общей транзакции | [Согласованность](persistence.md#согласованность-хранилищ) |
| Frontend | React, TypeScript, Vite, React Router, TanStack Query; shadcn/ui + Tailwind CSS, assistant-ui. Поставлен просмотр проверенных видов через PlantUML | [Рабочее место](frontend.md), [выбор библиотек](frontend-library-evaluation.md) |
| Конфигурация | Pydantic Settings, несекретный YAML приложения, environment overrides и secret files | [Настройки](configuration.md) |
| Поставка | `docker-compose.yml` для frontend/backend/PostgreSQL/PlantUML Server и durable Git/files; `docker-compose.vllm.yml` для локального vLLM; production — OpenShift с одним пишущим backend | [Развёртывание](deployment.md) |
| Качество | Ruff, Mypy, Pylint, Bandit, import-linter, WPS231, pytest; ESLint, Prettier, TypeScript strict, Vitest, Playwright | [Проверки](quality-and-testing.md) |
| Следующий результат | Самостоятельный путь от установки до скачанного чернового комплекта | [Очередь P01–P10](pull-request-roadmap.md#очередь-самостоятельного-испытания) |

## Что взято из Archi

Archi в среде не обнаружен; установки и практического испытания не было. Изучено [официальное руководство Archi 5.11](https://www.archimatetool.com/downloads/archi/Archi%20User%20Guide.pdf): разделы Model Tree, Concepts in the Model Tree and Views, Views, Viewpoints, Properties, Navigator. Выводы для нашей модели:

| Концепция Archi | Следствие для SolutionArchitectAI |
| --- | --- |
| Model Tree, Elements, Relationships | Каталог общих объектов и отношений, независимый от диаграмм; логические папки для навигации |
| Views | Несколько отображений одного объекта по ID; удаление из вида не равно удалению из модели |
| Viewpoints | Цель и допустимый состав представления; VIEW-01 примера — конкретный профиль, не полное покрытие ArchiMate |
| Properties | Семантические свойства объекта отделены от оформления его экземпляра в виде |
| Navigator и ссылки на виды | По объекту доступны отношения и список использующих его представлений; поиск в дереве |
| View Reference (Include) | Явная ссылка из одного вида на другой для вертикальной детализации и перехода к типовой схеме компонента |

Границы поддерживаемых областей и смысл Include закреплены в [профиле ArchiMate для solution architecture](../architecture.md). Повторное использование общей идентичности — обязательное свойство. Не требуется одна гигантская диаграмма или визуальный редактор уровня Archi. Для обмена через ArchiMate Model Exchange Format и работы с coArchi2 нужен проверенный round-trip с реальным редактором. В PR 5 автоматические проверки проектора и ручной просмотр схемы выполняются на синтетической модели без подключения Archi.

## Связь с требованиями и границы

FR-01–FR-05 поддерживают [роли и граф проектирования](agents.md); FR-06/08 — общую модель и её проекции; FR-07/09/10 — независимые проверки и выделение сомнительных предложений ИИ; FR-11 — [ветки, историю и согласование](git-workflow.md). Предложенные изменения пользовательских обязательств и критериев приёмки перечислены в [BRD](../BRD.md). Синтетический пример остаётся предметным эталоном для review.

Kafka, 2FA и прокси синтетической системы отчётности не становятся зависимостями помощника. PostgreSQL помощника нужен для его операционного состояния независимо от PostgreSQL в примере.

Открыты предметное согласование полного эталона, формат и условия обмена с внешним редактором, модели и цели смыслового качества. Реальные закрытые данные, удалённый доступ и эксплуатация в конкретной организации не разрешаются этим проектированием.

Краткий обзор для технического ревью: [Markdown](technical-decisions-summary.md) · [PDF](../pdf/technical-decisions.pdf).

## Тематическая навигация

| Тема | Документ |
| --- | --- |
| Backend: пакеты, зависимости, Protocol/ABC | [backend.md](backend.md) |
| Python Domain Model, операции, инварианты и представления | [domain-model.md](domain-model.md) |
| Порты PostgreSQL/Git/files и журнал согласованности | [persistence.md](persistence.md) |
| Ветки задач, commit/approval/merge, восстановление | [git-workflow.md](git-workflow.md) |
| Immutable файлы, S3 и source pins | [file-storage.md](file-storage.md) |
| Scope, фабрики ресурсов, отмена и async | [resource-lifecycle.md](resource-lifecycle.md) |
| Роли, контракты, промпты и полномочия | [agents.md](agents.md) |
| Операции проектирования, зависимости, resume | [agent-pipeline.md](agent-pipeline.md) |
| StructuredOutputGenerator и выбор библиотеки | [structured-output.md](structured-output.md) |
| Ограниченное продолжение анализа после временного отказа модели | [extraction-retry.md](extraction-retry.md) |
| Сборка контекста по версиям требований, решений и модели | [context-management.md](context-management.md) |
| Один Settings, источники и RetryConfig | [configuration.md](configuration.md) |
| Предварительный просмотр моделей и чат | [frontend.md](frontend.md) |
| Выбор frontend-библиотек и границы React Flow | [frontend-library-evaluation.md](frontend-library-evaluation.md) |
| Развёртывание и backup | [deployment.md](deployment.md) |
| Качество и тестирование | [quality-and-testing.md](quality-and-testing.md) |
| Выбор рабочего процесса, альтернативы и условия пересмотра | [architecture-workflow-decision.md](architecture-workflow-decision.md) |
| Вертикальные сценарии разработки | [implementation-plan.md](implementation-plan.md) |
