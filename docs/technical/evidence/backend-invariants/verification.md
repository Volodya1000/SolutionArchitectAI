# Проверки рефакторинга backend

База: `3f746ffc58e2154d3083b5e0da0ddb7f61972964`; PR #70 объединён в main.
Среда: Linux, CPython 3.13.9, Pydantic 2.14.4, SQLAlchemy 2.1.9, psycopg 3.3.9; зависимости из неизменённого `backend/uv.lock`.
Все обращения к LLM в проверках используют deterministic fake model, без платных запросов.

## База для сравнения

- `tools.quality backend-unit --coverage`: 1498 passed, 1 Windows-only skip.
- `tools.quality backend-integration --coverage`: 660 passed на настоящих PostgreSQL/Git/FileStorage.
- Исходный product-код находится в отдельном worktree; во время baseline suite он не изменялся.
- Sandbox network namespace блокировал закрытие AnyIO event loop; тот же тест вне sandbox проходил за 0.71 секунды. Незавершённые sandbox-прогоны не считаются прошедшими.

## Исполненные окончательные проверки

Результаты финального полного integration, совокупного coverage и GitHub Actions дополняются после завершения запуска.
Уже выполнены полные unit-прогоны и целевые реальные PostgreSQL проверки; промежуточные failures исправлялись без отключения gates.

```bash
uv run --locked --project backend python -m tools.quality backend-static
uv run --locked --project backend python -m tools.quality backend-unit --coverage
uv run --locked --project backend python -m tools.quality backend-integration --coverage --workers 4
uv run --locked --project backend python -m tools.export_openapi .build/backend-invariants/openapi-current.json
```

Backend-static включает Ruff, format, strict Mypy, Pylint, Bandit, cognitive complexity <=12,
SQLAlchemy/resource construction boundaries и все 11 import contracts. Пороги и исключения не менялись.
Frontend проверяется штатным GitHub Actions; локально изолированные frontend suites не запускались для backend-изменений.

## Форматные доказательства

- OpenAPI: побайтовое совпадение с main.
- ComponentDesignResponse, DataDesignResponse, InteractionDesignResponse, DesignResponse: побайтово совпадают native JSON schemas.
- Существующие independent backend-refactor fixtures проверяют storage JSON, manifest, context, preview, карточки и digests всех трёх scopes.
- Старый плоский `ProposalRecord.view` сохраняется при JSON round-trip, несмотря на внутреннюю композицию.
- Сериализация tuple остаётся JSON array; строгий native parsing сохраняется.
- Историческая диагностика draft остаётся закреплена за сохранённой ревизией; свежая validation не меняет архивный DTO.

## Исторические checkpoints

[Сравнение двух настоящих PostgreSQL запусков](checkpoint-comparison.json): old `c764ecf` -> main и old `c764ecf` -> эта ветка.
Оба останавливают partial extraction A с `model_profile_changed`; существующая защита не обходится.
Начальное SQL JSON/checkpoint состояние сравнивается без изменения данных. Из сравнения DTO исключены только вычисляемые сведения текущего pipeline;
новые optional profile defaults материализуются валидатором. Raw SQL JSON, channels и business data остаются в точном сравнении.
Эта проверка не объявляется пройденной для пяти сценариев.
