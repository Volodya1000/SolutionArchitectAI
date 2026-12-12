# Проверки рефакторинга backend

База исследования: `3f746ffc58e2154d3083b5e0da0ddb7f61972964`; PR #70 объединён в main.
Перед PR ветка перенесена на `d382ce5`; backend product-код между этими базами одинаков.
Среда: Linux, CPython 3.13.9, Pydantic 2.14.4, SQLAlchemy 2.1.9, psycopg 3.3.9; зависимости из неизменённого `backend/uv.lock`.
Все LLM-вызовы в проверках используют deterministic fake model, без платных запросов.

## Сравнение с базой

- Исходный полный backend-unit: **1498 passed, 1 Windows-only skip**.
- Исходный полный backend-integration: **660 passed** на настоящих PostgreSQL/Git/FileStorage.
- Product-код baseline находился в отдельном worktree и не изменялся.
- Полное baseline branch coverage получено из двух обязательных suites; отдельный deadline-тест повторён после сбоя под CPU-нагрузкой.
- Незавершённые sandbox-прогоны не считаются прошедшими: сетевой namespace блокировал закрытие AnyIO loop, тот же тест вне sandbox проходил за 0.71 секунды.

## Финальные локальные проверки

| Проверка | Наблюдённый результат |
| --- | --- |
| Backend-static | passed: Ruff/format, strict Mypy для 900 source/test/tool файлов, Pylint 10.00, Bandit, complexity <=12, все 11 import contracts |
| Полный backend-unit после защиты proposal writer | **1662 passed, 1 skip**, 112.99 s |
| Последние boundary additions | **112 passed**, включая 14 добавленных случаев; последующая типизация и lint пройдены |
| Полный backend-integration | **660 passed**, 736.39 s; штатные 2 workers |
| После защиты proposal writer: все proposal/applicability/sketch regressions | **113 passed**, 265.12 s; исходные race assertions и locks сохранены |
| Markdown, typos, actionlint, YAML, local links | пройдены; настройки gates не изменялись |
| OpenAPI и native LLM schemas | побайтово совпадают с базой |

Полный integration предшествует только последней проверке преемника proposal; после неё все 113 затронутых integration-сценариев пройдены отдельно.
GitHub Actions запускает полный набор на точном окончательном head. Первоначальный CI выявил нарушение pinned diagnostics;
исходный тест сохранён, поведение исправлено. На промежуточном `232471b` все десять CI jobs прошли.
Финальный CI также включает все 14 добавленных boundary cases: **1676 unit/adapters/quality cases**.
Текущий итог привязан к [checks PR #74](https://github.com/Volodya1000/SolutionArchitectAI/pull/74/checks)
и записан в описании PR; предыдущий успешный run не выдаётся за проверку последующего commit.

```bash
uv run --locked --project backend python -m tools.quality backend-static
uv run --locked --project backend python -m tools.quality backend-unit --coverage
uv run --locked --project backend python -m tools.quality backend-integration --coverage
uv run --locked --project backend python -m tools.export_openapi .build/backend-invariants/openapi-final.json
```

При параллельном локальном запуске использовался тот же `backend_unit(clean_environment())`
с отдельным COVERAGE_FILE, чтобы integration не затирал unit coverage. Выбор tests и параметры coverage не менялись.
GitHub Actions использует штатную CLI-команду. Frontend локально не изменялся и не проверялся отдельными suites;
его штатный CI job прошёл вместе с contracts/security, document-evaluation и acceptance на `232471b`.

## Покрытие без снижения

[Машиночитаемое сравнение и все счётчики](coverage.json): обязательные backend-unit и backend-integration объединены штатным
`tools.combine_coverage`, без изменения source/include/omit, branch mode, exclusions или порога 90%.

| Метрика | Main | Итоговое локальное измерение |
| --- | --- | --- |
| Совокупное line + branch coverage | 93.9359% | 94.2153% |
| Строки | 96.1664% | 96.3000% |
| Ветвления | 81.9533% | 83.3830% |

CI публикует свой независимый coverage JSON/XML. Небольшие различия с локальным измерением возможны
из-за timing/error paths; исходные тесты, таймауты и coverage assertions не ослаблены.

## Форматные доказательства

[SHA-256](contracts.json): OpenAPI и четыре native schemas — ComponentDesignResponse, DataDesignResponse,
InteractionDesignResponse, DesignResponse — побайтово совпадают с main.
Существующие independent backend-refactor fixtures проверяют storage JSON, manifest, context, preview,
карточки и digests всех трёх scopes. Старый плоский ProposalRecord.view сохраняется при JSON round-trip,
несмотря на внутреннюю композицию. Tuple остаётся JSON array, strict native parsing сохраняется.
Историческая диагностика draft закреплена за ревизией; свежая validation не меняет архивный DTO.

## Исторические checkpoints

[Сравнение настоящих PostgreSQL запусков](checkpoint-comparison.json): old `c764ecf` -> неизменённый main и old `c764ecf` -> refactor.
Повторы на чистых `9c4859d` и `232471b` подтвердили ту же причину отказа.
Сценарий A останавливается с **model_profile_changed**, сохраняя одну из трёх частей и исходный один request.
Защита не обходится; B–E после остановки A не объявляются пройденными.

Начальный SQL snapshot JSON и все checkpoint channels сравниваются точно до продолжения.
Из read DTO сравнения исключены только вычисляемые configuration_current/current_pipeline_versions;
новые optional profile defaults материализуются валидатором. Raw SQL JSON, parts, revisions и business data остаются в точном сравнении.
Это существующее ограничение после смены профилей/промптов; оно воспроизведено на product-коде main без изменений.
