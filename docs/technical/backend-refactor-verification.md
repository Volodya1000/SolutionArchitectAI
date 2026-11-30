# Приёмка архитектурного рефакторинга backend

Заключительные замечания после ревью `5ce98e5` и новые доказательства разобраны в
[дополнении по PR #29](pr29-final-review.md). Ниже сохранены результаты первоначальной приёмки.

Реализовано на основе актуальной `codex/pr4b-git-publication`, коммит [c764ecf](https://github.com/Volodya1000/SolutionArchitectAI/commit/c764ecf44bcffdb587b85058ab0587c2c09ab941). Учтены появившиеся после исходного анализа Git-публикация, восстановление и исторические артефакты.

[PR #29](https://github.com/Volodya1000/SolutionArchitectAI/pull/29) · [все коммиты](https://github.com/Volodya1000/SolutionArchitectAI/pull/29/commits). Merge не выполнялся. Рабочая ветка — `codex/backend-architecture-refactor`.

## Реализация

```text
application/
  services/                    публичные прикладные операции
  models/{inbound,outbound}/    публичные DTO и контракты зависимостей
  protocols/{inbound,outbound}/ входящие и исходящие порты
  errors/
  internal/
    agents/ architecture/ documents/ context/ models/
    policies/ prompts/ validation/ workflows/
infrastructure/
  llm/ resilience/ concurrency/ workers/
  extraction_graph.py
  git/ parsers/ storage/
presentation/
  routers/ dependencies/ error_handlers.py
persistence/ config/ di/ domain/
```

| Изменение                                                                                       | Разделение ответственности                                                                                                                                                                                                                                                                                 |
| ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Публичная граница и модели](https://github.com/Volodya1000/SolutionArchitectAI/commit/f0779c9) | DTO операций — inbound; записи хранилищ, модели SDK-обмена и исполнения — outbound; агентные входы/результаты и состояние — internal. Определения переиспользуются без одинаковых копий.                                                                                                                   |
| Вспомогательные сервисы                                                                         | `SourcePinService`, `AnalysisMapping`, publication helpers — `internal/architecture`; `DocumentIdentity` — `internal/documents`; общая проверка evidence — `internal/validation`. Правила workspace, immutable metadata, SHA-256, цитат и исторических digest сохранены.                                   |
| [Structured generation](https://github.com/Volodya1000/SolutionArchitectAI/commit/5accf7d)      | Внутренний workflow сохраняет контекст, бюджеты, eligibility, evidence/language validation и correction prompts. `StructuredModel`, decoder, retry и execution — разные технические порты. LangChainStructuredModel переиспользуется; JSON/Pydantic, timeout/cancel и Tenacity реализованы Infrastructure. |
| [Retry](https://github.com/Volodya1000/SolutionArchitectAI/commit/7256940)                      | Pure GenerationPolicy выдаёт технические RetrySettings; executor сохраняет exponential backoff, jitter и Retry-After. Предикат не изменяет бюджет после последней попытки. SQL transaction retry также перенесён в Infrastructure без изменения алгоритма.                                                 |
| [Workers](https://github.com/Volodya1000/SolutionArchitectAI/commit/65f0870)                    | ChatGenerationWorkflow и ExtractionExecutionWorkflow владеют операциями/статусами/восстановлением. Infrastructure владеет polling, TaskGroup, активными задачами, heartbeat и семафором. APP-scoped capacity общая для чата и extraction; универсальная иерархия workers не введена.                       |
| [LangGraph](https://github.com/Volodya1000/SolutionArchitectAI/commit/526a55f)                  | Этапы, переходы, continuation actions, candidate/final save и HITL-решения находятся в Application. Адаптер валидирует checkpoint и переводит решения в graph invocation/interrupt. Resume не разрешает завершение обязательного неразрешённого противоречия.                                              |
| DI и публикация                                                                                 | Решения подготовки task/repository и проверки recovery scope перенесены из ScopedArchitectureFactory в Application. Фабрика сохраняет сборку task-bound сервисов и тонкую последовательность их получения. Publication runner и recovery polling — Infrastructure.                                         |
| [HTTP dependencies](https://github.com/Volodya1000/SolutionArchitectAI/commit/4cd3908)          | Все architecture endpoints используют typed Depends; write-checks публикации сохраняют прежнюю возможность reconciliation/replay. Контроллеры чата вызывают ChatService; роутеры и обработчики ошибок находятся в Presentation.                                                                            |

StructuredOutputGenerator оставлен конкретным внутренним workflow: его оставшаяся ответственность прикладная. Дублирующий его интерфейс не добавлялся. Публично сериализуемые extraction/model profiles и StoredParse сохранены как inbound результаты исторических операций. Правила размещения и примеры зависимостей описаны один раз в [архитектуре backend](backend-architecture.md); AGENTS.md содержит краткие обязательные правила и ссылку.

## Контракты и импорты

Сохранены направления слоёв и независимость Infrastructure/Persistence. Application не импортирует Tenacity, SQLAlchemy, FastAPI, Dishka, LangChain или LangGraph; все импорты Tenacity теперь находятся в Infrastructure. Старые пути импорта удалены, compatibility facades не добавлялись.

Новый import-linter allowlist разрешает прямые импорты Presentation только из `services`, `models.inbound`, `protocols.inbound`, `errors`. Он обходит все модули и прямые рёбра графа, автоматически запрещает новые непубличные пакеты, учитывает relative/alias/TYPE_CHECKING импорты, разрешает транзитивную реализацию и не ограничивает DI. Проверка включена в существующий backend-static/CI и pre-commit configuration. Отрицательные пробы проверены; широких `ignore_imports` нет.

Подсчёт AST `ImportFrom` во всех Presentation-модулях:

| Метрика                                      |  До | После |
| -------------------------------------------- | --: | ----: |
| Прямые import statements из Application      |  38 |    47 |
| Импортированные имена                        |  82 |    90 |
| Различные Application-модули                 |  26 |    28 |
| Непосредственно используемые исходящие порты |   3 |     0 |
| Нарушения целевого allowlist после миграции  |   — |     0 |

Рост общего числа связан с переносом HTTP error handling из DI и явными типами Depends. Проверка полного import graph, включая TYPE_CHECKING, обнаружила **0 циклов**. Все **6 import-linter contracts** соблюдены.

## Верификация

| Проверка                                      | Фактический результат                                                                                                                                                                               |
| --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Unit + adapters + все quality tests           | **839 passed, 1 skipped**, 82,49 с; skip — Windows extended path на Linux                                                                                                                           |
| Полный PostgreSQL/LangGraph/HTTP/DI/Git набор | **410 passed**, 298,09 с; 4 существующих Alembic deprecation warnings                                                                                                                               |
| Совокупное branch coverage                    | **93,34%**, порог **90%** сохранён; 11 586 statements, 2 132 branches                                                                                                                               |
| Backend static                                | Ruff/format, strict Mypy (**505 файлов**), Pylint (**10/10**), Bandit, SQLAlchemy/private-member boundaries, import-linter, WPS231 — пройдены; добавленный integration test также проверен отдельно |
| Документация                                  | markdownlint-cli2 0.24.2, YAML, локальные ссылки — пройдены                                                                                                                                         |
| Независимое ревью                             | Два прохода по реализации и заключительным HTTP/DI изменениям; Critical/Important замечаний нет                                                                                                     |
| Публичный HTTP/OpenAPI                        | **Побайтное равенство**, 417 346 байт; SHA-256 `e4cc12664b2ea5c1de7362d0c2a74c5dd64ce4cce3041fbf3d88570ffb9147cb`                                                                                   |
| CI опубликованной реализации `98e9f92`        | [Application quality #56](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/46430974914) — success: backend, repository, frontend/build, contracts/security, E2E, coverage            |

Команды: `tools.quality backend-static`, pytest для `backend/tests/{unit,adapters,quality}` с socket policy проекта, `tools.quality backend-integration --coverage --reuse --workers 2`, `tools.quality coverage-combine`. После приёмки изолированные контейнеры/volumes удалены через `tools.quality integration-stop`.

Проверенные сценарии:

- Чат: success, сеть до ответа, частично сохранённый ответ без повторной генерации, отмена, deadline и retry-after; transaction retry не вкладывается сам в себя.
- Structured output: native/text, duplicate/nonfinite JSON (включая overflow), strict schema, refusal/truncation, коррекция, evidence/source language, контекст и общий durable request budget, отмена и cleanup.
- Extraction: несколько частей, candidate/final persistence, отсутствие блокеров, ожидание, HITL/resume, обязательное противоречие, смена цикла, восстановление после restart, старые имена checkpoint-узлов и отсутствующий legacy cycle=0.
- Идемпотентность документов/публикаций, импорт анализа, неизменяемость источников, task/workspace/repository isolation и запрет неавторизованной записи.
- [Общий слот чата/extraction](../../backend/tests/integration/test_worker_job_isolation.py): реальные HTTP, DI, SQL и fake LLM; операции ждут общий ресурс и завершаются после освобождения. Намеренная мутация с отдельным extraction-семафором обнаружена тестом, исходный код восстановлен.

## Границы результата

Реальные платные LLM API не вызывались: сценарии детерминированы fake LLM и контролируемыми HTTP-адаптерами. Windows-специфичная ветка path comparison здесь не выполнялась. Монолитный `tools.quality full` локально не запускался: проверки выполнялись отдельно, frontend/security/E2E подтверждены CI. Отдельный локальный Docker fault-smoke не запускался; restart/recovery проверены реальными процессными и PostgreSQL/LangGraph integration tests.

При одном локальном прогоне одновременно с тяжёлыми линтерами конкурентная публикация достигла существующего 2-секундного timeout Git lock (`publication_busy`). Лимит не увеличивался; сценарий прошёл изолированно, в заключительном полном прогоне и в CI. Это сохраняемый эксплуатационный предел, а не основание ослаблять тест.

В проверенных сценариях функциональных регрессий не выявлено; существенных оставшихся архитектурных замечаний независимое ревью не выявило. Финальный статус CI следует смотреть в PR: этот документ фиксирует завершённые локальные проверки и указанный успешный CI run, не предсказывает будущие прогоны.
