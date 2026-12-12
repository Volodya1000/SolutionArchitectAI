# Проверка архитектурного рефакторинга

База — `17b03222c1a69abeacab62027a23f0d34add9029`, снимок графа после выделения компонентов —
`6924eac`. Дополнительное сужение proposal capabilities сохраняет тот же module graph. Обязательный workflow проверяет окончательный PR head целиком:
[Application quality](https://github.com/Volodya1000/SolutionArchitectAI/actions/workflows/quality.yml?query=branch%3Arefactor%2Fbackend-architecture-boundaries).
Итог конкретного запуска и сравнение CI coverage фиксируются в описании PR.

## Исполнено локально

| Проверка                                                  | Результат                                                                                     |
| --------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| Полный `tools.quality backend-static`                     | passed: Ruff, format, strict Mypy, Pylint, Bandit, complexity, ORM/resource/import boundaries |
| Import Linter                                             | 15 kept, 0 broken; включая TYPE_CHECKING                                                      |
| Обязательный backend-unit/adapter набор                   | 2098 passed, 1 Windows-only skipped; 91,17 секунды                                            |
| Новые Application result/DTO regressions                  | 13 passed; отдельный запуск после добавления файла                                            |
| Полный `tools.quality quality-probes`                     | 147 passed, 41 deselected                                                                     |
| Клиентские API contracts и TypeScript architecture probes | passed, pnpm 12.21.0                                                                          |
| Prettier и Markdown lint                                  | passed                                                                                        |
| Архитектурные quality tests                               | 113 passed; включая синтетические запрещённые импорты и feature cycle                         |
| Полный `tools.quality backend-integration --coverage`     | 662 passed; 511,03 секунды, PostgreSQL/Git/FileStorage                                        |
| OpenAPI до/после                                          | Побайтное совпадение                                                                          |
| Pydeps/Pyreverse                                          | Все четыре темы до/после с DOT, SVG и PNG; схемы визуально проверены                          |
| Локальные Markdown destinations                           | passed                                                                                        |

Первые unit-тесты с `asyncio` задерживались в shell sandbox; проверка того же файла
в управляемом executor прошла (3 passed за 0,45 секунды), и полный набор запущен
там же. Для параллельных unit/integration использовались отдельные coverage files.
Окончательная статистика coverage берётся из CI на неизменном final head:
переезды строк во время локальной реализации делают промежуточные покрытия
неподходящими для количественного сравнения.

OpenAPI экспортирован одной реализацией `tools.export_openapi` с одинаковыми
зависимостями для двух checkout. SHA-256 обоих файлов:
`2d7c34f768ac5aa5971464e11ead788d4c7c71683703d76d6da8c9d0c9174907`.
Frontend contract generator дополнительно проверяется обязательным contracts job.

Существующие byte-level fixtures `test_backend_refactor_compatibility` проверяют
canonical JSON, manifest, input/review/candidate digests, previews и публичные
proposal views для component/data/interaction scopes. Тесты publication,
source pins, acceptance transactions, recovery/crash scenarios, clarification
history/resume и scope/access входят в полный integration набор. REST/SSE и
assembled Dishka containers входят в unit/adapter/integration наборы.

## Чувствительность регрессий

В отдельном Python-процессе `validate_analysis_selection` временно подменена
пустой функцией без изменения файлов. Из шести случаев пять закономерно упали:
незавершённое coverage, pending resume, другая cycle, отсутствие completion,
изменённые requirements. После завершения процесса обычные 13 тестов прошли.
Это проверяет способность новых утверждений обнаруживать пропуск правила.
Синтетические Import Linter probes аналогично вводят запрещённые runtime/
TYPE_CHECKING imports и двухпакетный цикл, ожидая именно BROKEN соответствующего
контракта; рабочий граф проходит KEPT.

## Обязательный CI

Workflow не изменён и сохраняет все jobs: backend-static, document-evaluation,
backend-unit, backend-integration, frontend, repository, contracts-security,
acceptance, coverage, verify. Порог покрытия 90%, strict checks и существующие
утверждения не ослаблялись. Базовый main прошёл
[run 48955956256](https://github.com/Volodya1000/SolutionArchitectAI/actions/runs/48955956256);
его combined branch coverage — **94,21%** (20989 statements, 4040 branches).
Результат PR сравнивается с этим запуском на тех же настройках.

Checkpoint schema, graph state, node names и persisted type paths не менялись;
дорогой исторический upgrade harness не перезапускался. Его opt-in требование
относится к изменению checkpoint-контракта. Ни реальные платные LLM-запросы,
ни merge не выполнялись.
